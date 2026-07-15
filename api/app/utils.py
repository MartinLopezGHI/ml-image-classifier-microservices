import hashlib
import os


def allowed_file(filename):
    """
    Checks if the format for the file received is acceptable. For this
    particular case, we must accept only image files. This is, files with
    extension ".png", ".jpg", ".jpeg" or ".gif".

    Parameters
    ----------
    filename : str
        Filename from werkzeug.datastructures.FileStorage file.

    Returns
    -------
    bool
        True if the file is an image, False otherwise.
    """
    # Set of allowed image extensions
    allowed_extensions = {".png", ".jpg", ".jpeg", ".gif"}

    # os.path.splitext() splits "photo.JPG" into ("photo", ".JPG").
    # We lowercase the extension so the check is case-insensitive.
    extension = os.path.splitext(filename)[1].lower()

    return extension in allowed_extensions


async def get_file_hash(file):
    """
    Returns a new filename based on the file content using MD5 hashing.
    It uses hashlib.md5() function from Python standard library to get
    the hash.

    Parameters
    ----------
    file : werkzeug.datastructures.FileStorage
        File sent by user.

    Returns
    -------
    str
        New filename based in md5 file hash.
    """
    # Read the entire file content and compute its MD5 hash.
    # Same content -> same hash -> same filename, so duplicated
    # uploads are stored only once (deduplication).
    content = await file.read()
    file_hash = hashlib.md5(content).hexdigest()

    # Return the file pointer to the beginning so the file can be
    # read again later (e.g. when saving it to disk).
    await file.seek(0)

    # Keep the original file extension so the file type is preserved.
    extension = os.path.splitext(file.filename)[1].lower()

    return f"{file_hash}{extension}"
