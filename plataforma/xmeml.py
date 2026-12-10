"""Peças comuns aos XMLs FCP7 (xmeml) importados no Premiere."""
import re
from pathlib import Path


def premiere_file_uri(path_uri):
    # Premiere for Windows can read an empty host as a network path when relinking a drive letter.
    return 'file://localhost' + path_uri[len('file://'):] if re.match(r'^file:///[A-Za-z]:/', path_uri) else path_uri


def path_url(path):
    """pathurl de uma mídia local, aceito pelo Premiere no macOS e no Windows."""
    return premiere_file_uri(Path(path).resolve().as_uri())
