from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, OperationFailure

# --- MongoDB Connection Details ---

MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_PORT = os.getenv("MONGO_PORT", "27017")
MONGO_USERNAME = os.getenv("MONGO_USERNAME", "admin")
MONGO_PASSWORD = os.getenv("MONGO_PASSWORD", "P@ssw0rd!!")

DB_NAME = "pdf_prediction_db"
COLLECTION_NAME = "tasks"

client = None # Initialize client to None

try:
    # Construct the MongoDB URI
    mongo_uri = f"mongodb://{MONGO_HOST}:{MONGO_PORT}/"

    print(f"Attempting to connect to MongoDB at {mongo_uri}")
    print(f"Using username: {MONGO_USERNAME}")
    
    # --- Connect with hardcoded authentication ---
    client = MongoClient(
        mongo_uri,
        username=MONGO_USERNAME,
        password=MONGO_PASSWORD,
        authSource='admin' 
    )

    # Test connection and authentication by pinging the admin database
    client.admin.command('ping')
    print("Successfully connected to MongoDB.")

    # Select the database and collection
    db = client[DB_NAME]
    collection = db[COLLECTION_NAME]

    print(f"\n--- Records from collection '{COLLECTION_NAME}' in database '{DB_NAME}' ---")
    
    # Query all records
    records = collection.find()
    
    found_records = False
    for record in records:
        print(record)
        found_records = True
    
    if not found_records:
        print("No records found.")

except ConnectionFailure as e:
    print(f"Error: MongoDB connection failed. Is MongoDB running and accessible on '{MONGO_HOST}:{MONGO_PORT}'? Details: {e}")
except OperationFailure as e:
    print(f"Error: MongoDB authentication or operation failed. Check your hardcoded username, password, and authSource ('admin'). Details: {e}")
except Exception as e:
    print(f"An unexpected error occurred: {e}")
finally:
    if client:
        client.close()
        print("\nMongoDB connection closed.")