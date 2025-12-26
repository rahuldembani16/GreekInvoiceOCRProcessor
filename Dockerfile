# Use a slim Python base image for smaller size
FROM python:3.10-slim-buster

# Set the working directory in the container
WORKDIR /app

# Install system dependencies:
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-ell \
    poppler-utils \
    libgl1-mesa-glx \
    # Add gnupg and wget for MongoDB GPG key if installing MongoDB client tools later,
    # but pymongo doesn't strictly need them on the host.
    # Just ensuring basic system dependencies are there for network operations.
    && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Copy the requirements file and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install curl for debugging purposes
RUN apt-get update && apt-get install -y curl --no-install-recommends && rm -rf /var/lib/apt/lists/*

# Copy the rest of the application code
COPY app.py .

# Expose the port FastAPI will run on
EXPOSE 5001

# Command to run the FastAPI application using Uvicorn
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "5001", "--workers", "1"]