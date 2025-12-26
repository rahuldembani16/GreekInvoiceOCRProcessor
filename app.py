from fastapi import FastAPI, Form, HTTPException, BackgroundTasks
from pydantic import BaseModel
import requests
import os
from tempfile import NamedTemporaryFile
import shutil
import base64
from PIL import Image
import time
import pytesseract
from pdf2image import convert_from_path
import cv2
import numpy as np
import traceback
from io import BytesIO
from PyPDF2 import PdfReader
import uuid
import asyncio
from starlette.concurrency import run_in_threadpool

# --- NEW: executor for CPU/GPU-bound work ---
from concurrent.futures import ThreadPoolExecutor
executor = ThreadPoolExecutor(max_workers=2)   # tune as needed
# -------------------------------------------------

# --- MongoDB Integration ---
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, OperationFailure

# MongoDB Connection - MODIFIED TO USE INDIVIDUAL ENV VARS
MONGO_HOST = os.getenv("MONGO_HOST")
MONGO_PORT = os.getenv("MONGO_PORT")
MONGO_USERNAME = os.getenv("MONGO_USERNAME")
MONGO_PASSWORD = os.getenv("MONGO_PASSWORD")

DB_NAME = os.getenv("MONGO_DB_NAME")
COLLECTION_NAME = os.getenv("MONGO_COLLECTION_NAME")

client = None
db = None
tasks_collection = None

try:
    # Construct base URI
    base_uri = f"mongodb://{MONGO_HOST}:{MONGO_PORT}/"

    # Connect to MongoDB with or without authentication
    if MONGO_USERNAME and MONGO_PASSWORD:
        # Authenticate against the 'admin' database, where MONGO_INITDB_ROOT_USERNAME creates the user
        client = MongoClient(
            base_uri,
            username=MONGO_USERNAME,
            password=MONGO_PASSWORD,
            authSource='admin' # Important: Authenticate against 'admin' database initially
        )
        print("Attempting to connect to MongoDB with authentication...")
    else:
        client = MongoClient(base_uri)
        print("WARNING: MongoDB authentication credentials (MONGO_USERNAME, MONGO_PASSWORD) not found. Attempting to connect without authentication. This is INSECURE for production.")
    
    client.admin.command('ping') # Test connection
    db = client[DB_NAME]
    tasks_collection = db[COLLECTION_NAME]
    print("Successfully connected to MongoDB!")
except ConnectionFailure as e:
    print(f"MongoDB connection failed: {e}. Running without persistence.")
    client = None
    db = None
    tasks_collection = None
except OperationFailure as e:
    print(f"MongoDB operation failed (e.g., authentication failure or incorrect database permissions): {e}. Running without persistence.")
    client = None
    db = None
    tasks_collection = None
except Exception as e:
    print(f"An unexpected error occurred during MongoDB connection: {e}. Running without persistence.")
    client = None
    db = None
    tasks_collection = None

# Fallback for task storage if MongoDB isn't available
if tasks_collection is None:
    print("WARNING: MongoDB connection failed or not configured. Tasks will NOT be persistent and will be stored in-memory. Data will be lost on restart.")
    in_memory_tasks = {} # For non-persistent fallback

app = FastAPI()

# --- Helper Functions (No Change) ---
def preprocess_image_for_ocr(image_pil):
    open_cv_image = np.array(image_pil)
    
    # Ensure image is grayscale
    if open_cv_image.ndim == 2:
        gray_image = open_cv_image
    elif open_cv_image.ndim == 3:
        channels = open_cv_image.shape[2]
        if channels == 1:
            gray_image = open_cv_image.squeeze(axis=2)
        elif channels == 3:
            gray_image = cv2.cvtColor(open_cv_image, cv2.COLOR_RGB2GRAY)
        elif channels == 4:
            gray_image = cv2.cvtColor(open_cv_image, cv2.COLOR_RGBA2GRAY)
        else:
            raise ValueError(f"Unsupported channels: {channels}")
    else:
        raise ValueError(f"Unsupported dimensionality: {open_cv_image.ndim}")

    if gray_image.size == 0:
        return image_pil
    
    # Apply thresholding
    _, thresh_image = cv2.threshold(gray_image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return Image.fromarray(thresh_image)

def extract_text_from_pdf_ocr(pdf_path):
    try:
        custom_config = r'--oem 3 --psm 3' 
        all_text = ""
        images = convert_from_path(pdf_path, dpi=300)
        
        if not images:
            return "No pages found in PDF"
        
        for page_num, image in enumerate(images):
            if image is None:
                continue
            
            try:
                processed_image = preprocess_image_for_ocr(image)
                text = pytesseract.image_to_string(
                    processed_image,
                    lang='ell+eng',
                    config=custom_config
                )
                all_text += f"Page {page_num + 1}:\n{text}\n\n"
            except Exception as e:
                all_text += f"Page {page_num + 1}: [Error processing page: {str(e)}]\n\n"
        
        return all_text.strip()
    
    except pytesseract.TesseractNotFoundError:
        return "Error: Tesseract OCR not found or not in PATH"
    except Exception as e:
        return f"Error extracting text from PDF: {str(e)}"

def query_model(prompt):
    ollama_url = os.getenv("OLLAMA_HOST_URL", "http://localhost:11434")
    llm_model_name = os.getenv("LLM_MODEL_NAME")

    url = f"{ollama_url}/api/generate"
    
    payload = {
        "model": llm_model_name, # Make sure this model is pulled in Ollama
        "prompt": prompt,
        "stream": False
    }
    headers = {
        "Content-Type": "application/json; charset=utf-8"
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=600)
        response.raise_for_status()
        return response.json().get("response", "No response from Ollama")
    except requests.exceptions.Timeout:
        return "Error: Ollama request timed out."
    except requests.exceptions.ConnectionError:
        return f"Error: Could not connect to Ollama at {ollama_url}. Is Ollama running and accessible from the container?"
    except requests.exceptions.HTTPError as e:
        try:
            error_details = response.json()
            return f"Error from Ollama ({response.status_code}): {error_details.get('error', response.text)}"
        except ValueError:
            return f"Error from Ollama ({response.status_code}): {response.text}"
    except Exception as e:
        return f"An unexpected error occurred while querying Ollama: {str(e)}"

# --- Task Management Functions ---

def update_task_status(task_id: str, status: str, result: str = None, error: str = None):
    """Updates the status of a task in MongoDB or in-memory."""
    if tasks_collection is not None:
        update_data = {"status": status, "last_updated": time.time()}
        if result:
            update_data["prediction"] = result
        if error:
            update_data["error"] = error
        
        try:
            tasks_collection.update_one(
                {"_id": task_id},
                {"$set": update_data}
            )
        except Exception as e:
            print(f"Error updating task {task_id} in MongoDB: {e}")
            # Fallback to in-memory if DB fails mid-task
            if 'in_memory_tasks' in globals() and task_id in in_memory_tasks:
                in_memory_tasks[task_id].update(update_data)
    else:
        # Fallback to in-memory
        if 'in_memory_tasks' in globals() and task_id in in_memory_tasks:
            in_memory_tasks[task_id].update({
                "status": status,
                "last_updated": time.time(),
                "prediction": result,
                "error": error
            })

def get_task_status(task_id: str):
    """Retrieves the status of a task from MongoDB or in-memory."""
    if tasks_collection is not None:
        try:
            task_info = tasks_collection.find_one({"_id": task_id})
            if task_info:
                # Convert MongoDB's _id to task_id for consistent response
                task_info['task_id'] = task_info.pop('_id')
            return task_info
        except Exception as e:
            print(f"Error retrieving task {task_id} from MongoDB: {e}")
            return in_memory_tasks.get(task_id) if 'in_memory_tasks' in globals() else None # Fallback
    else:
        return in_memory_tasks.get(task_id) if 'in_memory_tasks' in globals() else None

def create_task(task_id: str, prompt: str):
    """Creates a new task entry in MongoDB or in-memory."""
    task_data = {
        "_id": task_id,
        "status": "pending",
        #"prompt": prompt, # Uncomment if you want to store the prompt in DB
        "created_at": time.time(),
        "last_updated": time.time(),
        "prediction": None,
        "error": None
    }
    if tasks_collection is not None:
        try:
            tasks_collection.insert_one(task_data)
        except Exception as e:
            print(f"Error inserting task {task_id} into MongoDB: {e}")
            if 'in_memory_tasks' in globals():
                in_memory_tasks[task_id] = task_data # Fallback
    else:
        if 'in_memory_tasks' in globals():
            in_memory_tasks[task_id] = task_data


# --- Background Task Worker ---
def process_pdf_prediction_task(task_id: str, pdf_base64: str, prompt: str):
    tmp_pdf_path = None
    start_total = time.time()
    try:
        update_task_status(task_id, "processing")
        
        # Decode base64 to PDF bytes
        start_decode = time.time()
        pdf_bytes = base64.b64decode(pdf_base64)
        print(f"[Task {task_id}] Time to decode base64: {time.time() - start_decode:.2f} seconds")

        # Save to temporary PDF file
        start_save = time.time()
        with NamedTemporaryFile(suffix='.pdf', delete=False) as tmp_pdf:
            tmp_pdf.write(pdf_bytes)
            tmp_pdf_path = tmp_pdf.name
        print(f"[Task {task_id}] Time to save temp file: {time.time() - start_save:.2f} seconds")

        # Extract text using OCR
        start_ocr = time.time()
        pdf_content = extract_text_from_pdf_ocr(tmp_pdf_path)
        print(f"[Task {task_id}] Time for OCR (extract_text_from_pdf_ocr): {time.time() - start_ocr:.2f} seconds")
        print(f"[Task {task_id}] Extracted content length: {len(pdf_content)} characters")

        # Query Ollama model
        start_ollama_query = time.time()
        full_prompt = f"Context: {pdf_content}\n\nQuestion: {prompt}"
        prediction = query_model(full_prompt)
        print(f"[Task {task_id}] Time for Ollama query (query_model): {time.time() - start_ollama_query:.2f} seconds")
        
        print(f"[Task {task_id}] Total processing time: {time.time() - start_total:.2f} seconds")
        
        update_task_status(task_id, "completed", result=prediction)

    except Exception as e:
        error_message = f"Task failed: {str(e)}\n{traceback.format_exc()}"
        print(f"[Task {task_id}] Error: {error_message}")
        update_task_status(task_id, "failed", error=error_message)
    finally:
        if tmp_pdf_path and os.path.exists(tmp_pdf_path):
            os.remove(tmp_pdf_path)
            print(f"[Task {task_id}] Cleaned up temporary file: {tmp_pdf_path}")


# --- FastAPI Endpoints ---

class PdfPredictionRequest(BaseModel):
    pdf_base64: str
    prompt: str

# New endpoint for creating prediction tasks
@app.post("/predict-pdf")
async def create_prediction_task(
    request_data: PdfPredictionRequest,
    background_tasks: BackgroundTasks   # kept for signature compatibility, unused
):
    """
    Creates a new PDF prediction task and returns a task ID.
    The actual prediction runs in the background.
    """
    if not request_data.pdf_base64:
        raise HTTPException(status_code=400, detail="pdf_base64 field is missing.")
    if not request_data.prompt:
        raise HTTPException(status_code=400, detail="prompt field is missing.")

    task_id = str(uuid.uuid4())
    
    # Store initial task status in DB
    await run_in_threadpool(create_task, task_id, request_data.prompt) 

    # --- CHANGED: use ThreadPoolExecutor instead of BackgroundTasks ---
    executor.submit(
        process_pdf_prediction_task,
        task_id,
        request_data.pdf_base64,
        request_data.prompt
    )
    
    return {"task_id": task_id, "status": "processing", "message": "Task initiated. Use /predict-pdf/status/{task_id} to check its progress."}

# New endpoint for checking task status and retrieving prediction
@app.get("/predict-pdf/status/{task_id}")
async def get_prediction_status(task_id: str):
    """
    Retrieves the status and prediction (if available) for a given task ID.
    """
    task_info = get_task_status(task_id)

    if not task_info:
        raise HTTPException(status_code=404, detail="Task ID not found.")

    status = task_info.get("status")
    response_data = {"task_id": task_id, "status": status}

    if status == "completed":
        response_data["prediction"] = task_info.get("prediction")
        response_data["message"] = "Task completed successfully."
    elif status == "failed":
        response_data["error"] = task_info.get("error", "Unknown error.")
        response_data["message"] = "Task failed."
    else: # pending or processing
        response_data["message"] = "Task not finished yet. Please try again later."
    
    return response_data

# Original endpoint (renamed/modified to show how it would be replaced)
@app.post("/process-pdf-base64_sync/")
async def process_pdf_base64_sync(payload: dict):
    """
    Synchronous endpoint for direct PDF processing (for comparison/legacy).
    This will block until the prediction is complete.
    """
    start_total = time.time()
    pdf_base64 = payload.get('pdf_base64')
    prompt = payload.get('prompt')

    if not pdf_base64:
        raise HTTPException(status_code=400, detail="pdf_base64 field is missing.")
    if not prompt:
        raise HTTPException(status_code=400, detail="prompt field is missing.")

    tmp_pdf_path = None
    try:
        start_decode = time.time()
        pdf_bytes = base64.b64decode(pdf_base64)
        print(f"Time to decode base64: {time.time() - start_decode:.2f} seconds")

        start_save = time.time()
        with NamedTemporaryFile(suffix='.pdf', delete=False) as tmp_pdf:
            tmp_pdf.write(pdf_bytes)
            tmp_pdf_path = tmp_pdf.name
        print(f"Time to save temp file: {time.time() - start_save:.2f} seconds")

        start_ocr = time.time()
        pdf_content = extract_text_from_pdf_ocr(tmp_pdf_path)
        print(f"Time for OCR (extract_text_from_pdf_ocr): {time.time() - start_ocr:.2f} seconds")
        print(f"Extracted content length: {len(pdf_content)} characters")

        start_ollama_query = time.time()
        full_prompt = f"Context: {pdf_content}\n\nQuestion: {prompt}"
        response = query_model(full_prompt)
        print(f"Time for Ollama query (query_model): {time.time() - start_ollama_query:.2f} seconds")
        
        print(f"Total request time: {time.time() - start_total:.2f} seconds")
        return {"response": response}
    
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
    finally:
        if tmp_pdf_path and os.path.exists(tmp_pdf_path):
            os.remove(tmp_pdf_path)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5001)