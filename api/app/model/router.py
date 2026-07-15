import os
from typing import List

from app import db
from app import settings as config
from app import utils
from app.auth.jwt import get_current_user
from app.model.schema import PredictRequest, PredictResponse
from app.model.services import model_predict
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

router = APIRouter(tags=["Model"], prefix="/model")


@router.post("/predict")
async def predict(file: UploadFile, current_user=Depends(get_current_user)):
    rpse = {"success": False, "prediction": None, "score": None}

    # 1. Check a file was sent and that file is an image,
    #    see `allowed_file()` from `utils.py`.
    #    If the request is invalid we return HTTP 400 Bad Request.
    if not file or not utils.allowed_file(file.filename):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File type is not supported.",
        )

    # 2. Calculate the hash-based filename BEFORE storing the image,
    #    see `get_file_hash()` from `utils.py`. Identical images produce
    #    the same hash, so they are not written to disk twice.
    file_hash = await utils.get_file_hash(file)
    file_path = os.path.join(config.UPLOAD_FOLDER, file_hash)

    # Store the image to disk only if it doesn't already exist
    # (deduplication in action).
    if not os.path.exists(file_path):
        contents = await file.read()
        with open(file_path, "wb") as f:
            f.write(contents)

    # 3. Send the file to be processed by the `model` service,
    #    see `model_predict()` from `services.py`. This queues the job
    #    in Redis and waits until the result is available.
    prediction, score = await model_predict(file_hash)

    # 4. Update and return `rpse` dict with the corresponding values.
    rpse["success"] = True
    rpse["prediction"] = prediction
    rpse["score"] = score
    rpse["image_file_name"] = file_hash

    return PredictResponse(**rpse)
