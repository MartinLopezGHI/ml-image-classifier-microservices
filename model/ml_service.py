import json
import os
import time

import numpy as np
import redis
import settings
from tensorflow.keras.applications import ResNet50
from tensorflow.keras.applications.resnet50 import decode_predictions, preprocess_input
from tensorflow.keras.preprocessing import image

# Connect to Redis using the settings module values.
db = redis.Redis(
    host=settings.REDIS_IP,
    port=settings.REDIS_PORT,
    db=settings.REDIS_DB_ID,
)

# Load the ML model ONCE at module level (loading is expensive).
model = ResNet50(include_top=True, weights="imagenet")


def load_and_preprocess(image_name):
    """
    Load a single image from the uploads folder and preprocess it
    for ResNet50, WITHOUT the batch dimension.

    Returns
    -------
    np.array of shape (224, 224, 3)
    """
    img_path = os.path.join(settings.UPLOAD_FOLDER, image_name)
    img = image.load_img(img_path, target_size=(224, 224))
    x = image.img_to_array(img)
    x = preprocess_input(x)
    return x


def predict(image_name):
    """
    Run the model over a SINGLE image. Kept for compatibility
    (unit tests use this function).

    Returns
    -------
    class_name, pred_probability : tuple(str, float)
    """
    x = load_and_preprocess(image_name)
    # Add the batch dimension -> (1, 224, 224, 3)
    x = np.expand_dims(x, axis=0)

    preds = model.predict(x)
    _, class_name, pred_probability = decode_predictions(preds, top=1)[0][0]
    pred_probability = round(float(pred_probability), 4)

    return class_name, pred_probability


def predict_batch(image_names):
    """
    Run the model over a BATCH of images in a single forward pass.
    Batching amortizes the per-call overhead of the model, increasing
    throughput under load.

    Parameters
    ----------
    image_names : list of str

    Returns
    -------
    list of tuple(str, float)
        (class_name, probability) for each image, same order as input.
    """
    # Stack all preprocessed images into one array
    # of shape (batch_size, 224, 224, 3).
    batch = np.stack([load_and_preprocess(name) for name in image_names])

    # ONE model call for the whole batch.
    preds = model.predict(batch)

    # decode_predictions returns one list of predictions per image.
    results = []
    for decoded in decode_predictions(preds, top=1):
        _, class_name, pred_probability = decoded[0]
        results.append((class_name, round(float(pred_probability), 4)))

    return results


def classify_process():
    """
    Loop indefinitely asking Redis for new jobs, processing them
    in adaptive batches:
      1. Block until at least one job is available (brpop).
      2. Opportunistically drain up to BATCH_SIZE - 1 extra jobs
         already waiting in the queue (non-blocking rpop).
      3. Run ONE model call for the whole batch.
      4. Store each result in Redis under its original job ID.
    Under low load this behaves exactly like the sequential version
    (batches of size 1); under high load batches grow automatically.
    """
    while True:
        jobs = []

        # 1. Take the first job, blocking until one arrives.
        _, job_data = db.brpop(settings.REDIS_QUEUE)
        jobs.append(json.loads(job_data.decode("utf-8")))

        # 2. Drain more jobs if they are already queued (non-blocking).
        # rpop returns None immediately when the queue is empty.
        while len(jobs) < settings.BATCH_SIZE:
            job_data = db.rpop(settings.REDIS_QUEUE)
            if job_data is None:
                break
            jobs.append(json.loads(job_data.decode("utf-8")))

        # 3. Run the model once for the whole batch.
        image_names = [job["image_name"] for job in jobs]
        results = predict_batch(image_names)

        # 4. Store each result using its original job ID as key.
        for job, (class_name, pred_probability) in zip(jobs, results):
            output = {"prediction": class_name, "score": pred_probability}
            db.set(job["id"], json.dumps(output))

        # Sleep for a bit
        time.sleep(settings.SERVER_SLEEP)


if __name__ == "__main__":
    print("Launching ML service (batch mode)...")
    classify_process()
