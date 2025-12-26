# PDF and Image Processing with LLM Integration

This project provides a FastAPI application for processing PDF and image files, extracting text using OCR, and leveraging a Large Language Model (LLM) for further analysis or interaction. It's designed to be easily deployable using Docker and Docker Compose, with MongoDB for persistent task storage.

## Features

*   **PDF and Image OCR**: Extracts text from PDF documents and various image formats using Tesseract OCR. It has shown strong performance with Greek language invoices and can be configured for other languages.
*   **LLM Integration**: Interfaces with an Ollama-compatible LLM service for natural language processing tasks based on extracted text.
*   **Asynchronous Task Processing**: Handles computationally intensive OCR and LLM tasks asynchronously to maintain API responsiveness.
*   **MongoDB Persistence**: Stores task statuses and results in a MongoDB database.
*   **Dockerized Deployment**: Provides `Dockerfile` and `docker-compose.yml` for easy setup and deployment.

## Technologies Used

*   **FastAPI**: High-performance web framework for building APIs.
*   **Pydantic**: Data validation and settings management using Python type hints.
*   **Pillow (PIL)**: Image processing library.
*   **PyTesseract**: Python wrapper for Google's Tesseract-OCR Engine.
*   **pdf2image**: Converts PDF pages into images.
*   **OpenCV (cv2)**: Computer vision library for image preprocessing.
*   **PyPDF2**: PDF manipulation library.
*   **Uvicorn**: ASGI server for running FastAPI applications.
*   **PyMongo**: Python driver for MongoDB.
*   **Docker & Docker Compose**: For containerization and orchestration.
*   **Ollama**: For running large language models locally.

## Setup and Installation

This project uses Docker Compose for easy setup. Ensure you have Docker and Docker Compose installed on your system.

1.  **Clone the repository**:
    ```bash
    git clone <your-repository-url>
    cd <your-project-directory>
    ```

2.  **Create a `.env` file**:
    Create a file named `.env` in the root directory of the project. This file will store your environment variables, including sensitive credentials. **Crucially, this file should NOT be committed to version control.** It is already added to `.gitignore` to prevent accidental commits. Refer to the "Environment Variables" section for required variables.

    Example `.env` file:
    ```
    MONGO_HOST=mongodb
    MONGO_PORT=27017
    MONGO_USERNAME=admin
    MONGO_PASSWORD=your_mongodb_root_password
    MONGO_DB_NAME=pdf_prediction_db
    MONGO_COLLECTION_NAME=tasks
    OLLAMA_HOST_URL=http://host.docker.internal:11434 # Or your Ollama host
    LLM_MODEL_NAME=llama2 # Or your preferred LLM model
    ```
    **Note**: `host.docker.internal` is a special DNS name that resolves to the internal IP address of the host from within a Docker container. If Ollama is running directly on your host machine, this is likely the correct value. Adjust if Ollama is running elsewhere.

3.  **Start Ollama**:
    Ensure you have Ollama running and the desired LLM model pulled. For example, to pull `llama2`:
    ```bash
    ollama pull llama2
    ```

4.  **Build and run the services**:
    ```bash
    docker-compose up --build -d
    ```
    This command will build the `pdf-processor` image, start the MongoDB service, and then start the FastAPI application. The `-d` flag runs the services in detached mode.

5.  **Verify services**:
    You can check the status of your services:
    ```bash
    docker-compose ps
    ```
    The FastAPI application should be accessible at `http://localhost:5001`.

## Usage

Once the services are running, you can interact with the FastAPI application's endpoints.

*   **API Documentation**: Access the interactive API documentation (Swagger UI) at `http://localhost:5001/docs`.
*   **Example Endpoint (Conceptual)**:
    To process a PDF and get an LLM response:
    ```bash
    curl -X POST "http://localhost:5001/process-pdf-with-llm" \
         -H "Content-Type: application/json" \
         -d '{
               "pdf_url": "http://example.com/path/to/your/document.pdf",
               "llm_prompt": "Summarize the key points of this document."
             }'
    ```
    (Note: The actual endpoints and request bodies will depend on the implementation in `app.py`.)

## Environment Variables

The application relies on several environment variables for configuration, especially for connecting to MongoDB and the Ollama service. These should be defined in your `.env` file.

*   `MONGO_HOST`: Hostname or IP address of the MongoDB server (e.g., `mongodb` when using Docker Compose).
*   `MONGO_PORT`: Port of the MongoDB server (e.g., `27017`).
*   `MONGO_USERNAME`: MongoDB root username.
*   `MONGO_PASSWORD`: MongoDB root password.
*   `MONGO_DB_NAME`: The name of the database to use (e.g., `pdf_prediction_db`).
*   `MONGO_COLLECTION_NAME`: The name of the collection for storing tasks (e.g., `tasks`).
*   `OLLAMA_HOST_URL`: The URL where your Ollama service is running (e.g., `http://host.docker.internal:11434`).
*   `LLM_MODEL_NAME`: The name of the LLM model to use with Ollama (e.g., `llama2`).

## Sensitive Data Handling

It is crucial to handle sensitive information, such as database credentials, securely. This project uses environment variables loaded from a `.env` file (via `docker-compose.yml`) to manage these secrets.

**Important Security Note**:
The `query_mongodb.py` script currently contains hardcoded MongoDB credentials. **This is a security risk and should be updated immediately.** For production environments, it is highly recommended to:

1.  **Remove hardcoded credentials**: Modify `query_mongodb.py` to load credentials from environment variables, similar to `app.py`.
2.  **Use a secrets management system**: For more robust security, consider using dedicated secrets management solutions (e.g., Docker Secrets, Kubernetes Secrets, HashiCorp Vault, AWS Secrets Manager, Azure Key Vault) instead of `.env` files in production.

## Project Structure

```
.
├── .env                      # Environment variables (ignored by Git)
├── Dockerfile                # Defines the Docker image for the FastAPI app
├── app.py                    # Main FastAPI application logic
├── docker-compose.yml        # Defines and runs multi-container Docker applications
├── query_mongodb.py          # Utility script for querying MongoDB (contains hardcoded credentials)
└── requirements.txt          # Python dependencies
```