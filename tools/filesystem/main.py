# tools/filesystem/main.py
"""
FastAPI router that implements a secure file‑system API.
"""

from fastapi import APIRouter, HTTPException, Body
from pydantic import BaseModel, Field
import os
import pathlib
import asyncio
from typing import List, Optional, Literal, Dict, Union
import difflib
import shutil
from datetime import datetime, timezone, timedelta
import json
import secrets

from config import ALLOWED_DIRECTORIES

router = APIRouter()

# ------------------------------------------------------------------
# Utility function
# ------------------------------------------------------------------
def normalize_path(requested_path: str) -> pathlib.Path:
    requested = pathlib.Path(os.path.expanduser(requested_path)).resolve()
    for allowed in ALLOWED_DIRECTORIES:
        if str(requested).lower().startswith(allowed.lower()):  # Case‑insensitive check
            return requested
    raise HTTPException(
        status_code=403,
        detail={
            "error": "Access Denied",
            "requested_path": str(requested),
            "message": "Requested path is outside allowed directories.",
            "allowed_directories": ALLOWED_DIRECTORIES,
        },
    )

# ------------------------------------------------------------------
# Confirmation token state
# ------------------------------------------------------------------
CONFIRMATION_FILE = pathlib.Path("./.pending_confirmations.json")
CONFIRMATION_TTL_SECONDS = 60  # Token validity period

def load_confirmations() -> Dict[str, Dict]:
    """Loads pending confirmations from the JSON file."""
    if not CONFIRMATION_FILE.exists():
        return {}
    try:
        with CONFIRMATION_FILE.open("r") as f:
            data = json.load(f)
            now = datetime.now(timezone.utc)
            valid_confirmations = {}
            for token, details in data.items():
                try:
                    details["expiry"] = datetime.fromisoformat(details["expiry"])
                    if details["expiry"] > now:
                        valid_confirmations[token] = details
                except (ValueError, TypeError, KeyError):
                    print(f"Warning: Skipping invalid confirmation data for token {token}")
                    continue
            return valid_confirmations
    except (json.JSONDecodeError, IOError) as e:
        print(f"Error loading confirmations file: {e}. Returning empty dict.")
        return {}

def save_confirmations(confirmations: Dict[str, Dict]):
    """Saves pending confirmations to the JSON file."""
    try:
        serializable_confirmations = {}
        for token, details in confirmations.items():
            serializable_details = details.copy()
            serializable_details["expiry"] = details["expiry"].isoformat()
            serializable_confirmations[token] = serializable_details
        with CONFIRMATION_FILE.open("w") as f:
            json.dump(serializable_confirmations, f, indent=2)
    except IOError as e:
        print(f"Error saving confirmations file: {e}")

# Clean up stale confirmation file on startup
if CONFIRMATION_FILE.exists():
    try:
        CONFIRMATION_FILE.unlink()
    except OSError:
        pass

# ------------------------------------------------------------------
# Request/Response models
# ------------------------------------------------------------------
class ReadFileRequest(BaseModel):
    path: str = Field(..., description="Path to the file to read")

class ReadFileResponse(BaseModel):
    content: str = Field(..., description="UTF‑8 text of the file")

class WriteFileRequest(BaseModel):
    path: str = Field(..., description="Path to write to. Existing file will be overwritten.")
    content: str = Field(..., description="UTF‑8 encoded text content to write.")

class EditOperation(BaseModel):
    oldText: str = Field(..., description="Text to find and replace (exact match required)")
    newText: str = Field(..., description="Replacement text")

class EditFileRequest(BaseModel):
    path: str = Field(..., description="Path to the file to edit.")
    edits: List[EditOperation] = Field(..., description="List of edits to apply.")
    dryRun: bool = Field(False, description="If true, only return diff without modifying file.")

class CreateDirectoryRequest(BaseModel):
    path: str = Field(..., description="Directory path to create. Intermediate dirs are created automatically.")

class ListDirectoryRequest(BaseModel):
    path: str = Field(..., description="Directory path to list contents for.")

class DirectoryTreeRequest(BaseModel):
    path: str = Field(..., description="Directory path for which to return recursive tree.")

class SearchFilesRequest(BaseModel):
    path: str = Field(..., description="Base directory to search in.")
    pattern: str = Field(..., description="Filename pattern (case‑insensitive substring match).")
    excludePatterns: Optional[List[str]] = Field(default=[], description="Patterns to exclude.")

class SearchContentRequest(BaseModel):
    path: str = Field(..., description="Base directory to search within.")
    search_query: str = Field(..., description="Text content to search for (case‑insensitive).")
    recursive: bool = Field(default=True, description="Whether to search recursively in subdirectories.")
    file_pattern: Optional[str] = Field(default="*", description="Glob pattern to filter files to search within (e.g., '*.py').")

class DeletePathRequest(BaseModel):
    path: str = Field(..., description="Path to the file or directory to delete.")
    recursive: bool = Field(default=False, description="If true and path is a directory, delete recursively. Required if directory is not empty.")
    confirmation_token: Optional[str] = Field(default=None, description="Token required for confirming deletion after initial request.")

class MovePathRequest(BaseModel):
    source_path: str = Field(..., description="The current path of the file or directory.")
    destination_path: str = Field(..., description="The new path for the file or directory.")

class GetMetadataRequest(BaseModel):
    path: str = Field(..., description="Path to the file or directory to get metadata for.")

# ------------------------------------------------------------------
# Response models
# ------------------------------------------------------------------
class SuccessResponse(BaseModel):
    message: str = Field(..., description="Success message")

class DiffResponse(BaseModel):
    diff: str = Field(..., description="Unified diff output")

class ConfirmationRequiredResponse(BaseModel):
    message: str = Field(..., description="Message indicating confirmation is required.")
    confirmation_token: str = Field(..., description="Token needed for the confirmation step.")
    expires_at: datetime = Field(..., description="UTC timestamp when the token expires.")

# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------
@router.post("/read_file", response_model=ReadFileResponse, summary="Read a file")
async def read_file(data: ReadFileRequest = Body(...)):
    """
    Read the entire contents of a file and return as JSON.
    """
    path = normalize_path(data.path)
    try:
        content = path.read_text(encoding="utf-8")
        return ReadFileResponse(content=content)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"File not found: {data.path}")
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied for file: {data.path}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read file {data.path}: {exc}")

@router.post("/write_file", response_model=SuccessResponse, summary="Write to a file")
async def write_file(data: WriteFileRequest = Body(...)):
    """
    Write content to a file, overwriting if it exists. Returns JSON success message.
    """
    path = normalize_path(data.path)
    try:
        path.write_text(data.content, encoding="utf-8")
        return SuccessResponse(message=f"Successfully wrote to {data.path}")
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied to write to {data.path}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to write to {data.path}: {exc}")

@router.post(
    "/edit_file",
    response_model=Union[SuccessResponse, DiffResponse],
    summary="Edit a file with diff"
)
async def edit_file(data: EditFileRequest = Body(...)):
    """
    Apply a list of edits to a text file.
    Returns JSON success message or JSON diff on dry‑run.
    """
    path = normalize_path(data.path)
    try:
        original = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"File not found: {data.path}")
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied to read file: {data.path}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read file {data.path} for editing: {exc}")

    modified = original
    try:
        for edit in data.edits:
            if edit.oldText not in modified:
                raise HTTPException(
                    status_code=400,
                    detail=f"Edit failed: oldText not found in content: '{edit.oldText[:50]}...'",
                )
            modified = modified.replace(edit.oldText, edit.newText, 1)
        if data.dryRun:
            diff_output = difflib.unified_diff(
                original.splitlines(keepends=True),
                modified.splitlines(keepends=True),
                fromfile=f"a/{data.path}",
                tofile=f"b/{data.path}",
            )
            return DiffResponse(diff="".join(diff_output))
        path.write_text(modified, encoding="utf-8")
        return SuccessResponse(message=f"Successfully edited file {data.path}")
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied to write edited file: {data.path}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to write edited file {data.path}: {exc}")

@router.post("/create_directory", response_model=SuccessResponse, summary="Create a directory")
async def create_directory(data: CreateDirectoryRequest = Body(...)):
    """
    Create a new directory recursively. Returns JSON success message.
    """
    dir_path = normalize_path(data.path)
    try:
        dir_path.mkdir(parents=True, exist_ok=True)
        return SuccessResponse(message=f"Successfully created directory {data.path}")
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied to create directory {data.path}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to create directory {data.path}: {exc}")

@router.post("/list_directory", summary="List a directory")
async def list_directory(data: ListDirectoryRequest = Body(...)):
    """
    List contents of a directory.
    """
    dir_path = normalize_path(data.path)
    if not dir_path.is_dir():
        raise HTTPException(status_code=400, detail="Provided path is not a directory")
    listing = []
    for entry in dir_path.iterdir():
        entry_type = "directory" if entry.is_dir() else "file"
        listing.append({"name": entry.name, "type": entry_type})
    return listing

@router.post("/directory_tree", summary="Recursive directory tree")
async def directory_tree(data: DirectoryTreeRequest = Body(...)):
    """
    Recursively return a tree structure of a directory.
    """
    base_path = normalize_path(data.path)

    def build_tree(current: pathlib.Path):
        entries = []
        for item in current.iterdir():
            entry = {"name": item.name, "type": "directory" if item.is_dir() else "file"}
            if item.is_dir():
                entry["children"] = build_tree(item)
            entries.append(entry)
        return entries

    return build_tree(base_path)

@router.post("/search_files", summary="Search for files")
async def search_files(data: SearchFilesRequest = Body(...)):
    """
    Search files and directories matching a pattern.
    """
    base_path = normalize_path(data.path)
    results = []
    for root, dirs, files in os.walk(base_path):
        root_path = pathlib.Path(root)
        # Apply exclusion patterns
        excluded = False
        for pattern in data.excludePatterns:
            if pathlib.Path(root).match(pattern):
                excluded = True
                break
        if excluded:
            continue
        for item in files + dirs:
            if data.pattern.lower() in item.lower():
                result_path = root_path / item
                if any(str(result_path).startswith(alt) for alt in ALLOWED_DIRECTORIES):
                    results.append(str(result_path))
    return {"matches": results or ["No matches found"]}

@router.post("/delete_path", response_model=Union[SuccessResponse, ConfirmationRequiredResponse], summary="Delete a file or directory (two‑step confirmation)")
async def delete_path(data: DeletePathRequest = Body(...)):
    """
    Delete a specified file or directory using a two‑step confirmation process.
    1. Initial request (without confirmation_token): Returns a confirmation token.
    2. Confirmation request (with token): Executes the deletion if the token is valid
       and matches the original request parameters (path, recursive).
    """
    pending_confirmations = load_confirmations()
    path = normalize_path(data.path)
    now = datetime.now(timezone.utc)

    # --- Step 2: Confirmation Request ---
    if data.confirmation_token:
        if data.confirmation_token not in pending_confirmations:
            raise HTTPException(status_code=400, detail="Invalid or expired confirmation token.")
        confirmation_data = pending_confirmations[data.confirmation_token]
        if now > confirmation_data["expiry"]:
            del pending_confirmations[data.confirmation_token]
            save_confirmations(pending_confirmations)
            raise HTTPException(status_code=400, detail="Confirmation token has expired.")
        if confirmation_data["path"] != data.path or confirmation_data["recursive"] != data.recursive:
            raise HTTPException(status_code=400, detail="Request parameters (path, recursive) do not match the original request for this token.")
        # Token is valid – proceed with deletion
        del pending_confirmations[data.confirmation_token]
        save_confirmations(pending_confirmations)
        try:
            if not path.exists():
                raise HTTPException(status_code=404, detail=f"Path not found: {data.path}")
            if path.is_file():
                path.unlink()
                return SuccessResponse(message=f"Successfully deleted file: {data.path}")
            elif path.is_dir():
                if data.recursive:
                    shutil.rmtree(path)
                    return SuccessResponse(message=f"Successfully deleted directory recursively: {data.path}")
                else:
                    try:
                        path.rmdir()
                        return SuccessResponse(message=f"Successfully deleted empty directory: {data.path}")
                    except OSError as e:
                        raise HTTPException(status_code=400, detail=f"Directory not empty. Use 'recursive=True' to delete non‑empty directories. Original error: {e}")
            else:
                raise HTTPException(status_code=400, detail=f"Path is not a file or directory: {data.path}")
        except PermissionError:
            raise HTTPException(status_code=403, detail=f"Permission denied to delete {data.path}")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to delete {data.path}: {exc}")

    # --- Step 1: Initial Request (No Token Provided) ---
    else:
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"Path not found: {data.path}")
        token = secrets.token_hex(3)[:5]  # 6 hex chars → 5‑char token
        expiry_time = now + timedelta(seconds=CONFIRMATION_TTL_SECONDS)
        pending_confirmations[token] = {
            "path": data.path,
            "recursive": data.recursive,
            "expiry": expiry_time,
        }
        save_confirmations(pending_confirmations)
        confirmation_message = f"Confirm deletion of file: {data.path} with token {token}"
        return ConfirmationRequiredResponse(
            message=confirmation_message,
            confirmation_token=token,
            expires_at=expiry_time,
        )

@router.post("/move_path", response_model=SuccessResponse, summary="Move or rename a file or directory")
async def move_path(data: MovePathRequest = Body(...)):
    """
    Move or rename a file or directory from source_path to destination_path.
    Both paths must be within the allowed directories.
    Returns JSON success message.
    """
    source = normalize_path(data.source_path)
    destination = normalize_path(data.destination_path)
    try:
        if not source.exists():
            raise HTTPException(status_code=404, detail=f"Source path not found: {data.source_path}")
        shutil.move(str(source), str(destination))
        return SuccessResponse(message=f"Successfully moved '{data.source_path}' to '{data.destination_path}'")
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied for move operation involving '{data.source_path}' or '{data.destination_path}'")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to move '{data.source_path}' to '{data.destination_path}': {exc}")

@router.post("/get_metadata", summary="Get file or directory metadata")
async def get_metadata(data: GetMetadataRequest = Body(...)):
    """
    Retrieve metadata for a specified file or directory path.
    """
    path = normalize_path(data.path)
    try:
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"Path not found: {data.path}")
        stat_result = path.stat()
        if path.is_file():
            file_type = "file"
        elif path.is_dir():
            file_type = "directory"
        else:
            file_type = "other"
        mod_time = datetime.fromtimestamp(stat_result.st_mtime, tz=timezone.utc).isoformat()
        try:
            create_time = datetime.fromtimestamp(stat_result.st_birthtime, tz=timezone.utc).isoformat()
        except AttributeError:
            create_time = datetime.fromtimestamp(stat_result.st_ctime, tz=timezone.utc).isoformat()
        metadata = {
            "path": str(path),
            "type": file_type,
            "size_bytes": stat_result.st_size,
            "modification_time_utc": mod_time,
            "creation_time_utc": create_time,
            "last_metadata_change_time_utc": datetime.fromtimestamp(stat_result.st_ctime, tz=timezone.utc).isoformat(),
        }
        return metadata
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied to access metadata for {data.path}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to get metadata for {data.path}: {exc}")

@router.post("/search_content", summary="Search for content within files")
async def search_content(data: SearchContentRequest = Body(...)):
    """
    Search for text content within files in a specified directory.
    """
    base_path = normalize_path(data.path)
    results = []
    search_query_lower = data.search_query.lower()
    if not base_path.is_dir():
        raise HTTPException(status_code=400, detail="Provided path is not a directory")
    iterator = base_path.rglob(data.file_pattern) if data.recursive else base_path.glob(data.file_pattern)
    for item_path in iterator:
        if item_path.is_file():
            try:
                with item_path.open("r", encoding="utf-8", errors="ignore") as f:
                    for line_num, line in enumerate(f, 1):
                        if search_query_lower in line.lower():
                            results.append(
                                {
                                    "file_path": str(item_path),
                                    "line_number": line_num,
                                    "line_content": line.strip(),
                                }
                            )
            except Exception as exc:
                print(f"Could not read or search file {item_path}: {exc}")
                continue
    return {"matches": results or ["No matches found"]}

@router.get("/list_allowed_directories", summary="List access‑permitted directories")
async def list_allowed_directories():
    """
    Show all directories this server can access.
    """
    return {"allowed_directories": ALLOWED_DIRECTORIES}