'''
StorageNode.py

Thin re-export shim: the real implementation lives in FolderStructure_User.Resource.StorageNode. This keeps
the flat `FolderStructure_User.StorageNode` import path working for callers outside this package (e.g. the
AI module), without duplicating the class definitions.
'''
from FolderStructure_User.Resource.StorageNode import EntryType, File, Folder, StorageNode

__all__ = ["EntryType", "File", "Folder", "StorageNode"]
