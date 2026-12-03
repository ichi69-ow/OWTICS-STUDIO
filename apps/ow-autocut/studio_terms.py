"""Resolve shared studio terms when running inside the studio repo; standalone stays independent."""
import importlib.util, os
from pathlib import Path
def shared():
    candidates=[Path(os.environ['OWTICS_STUDIO_ROOT'])] if os.getenv('OWTICS_STUDIO_ROOT') else list(Path(__file__).resolve().parents)
    for root in candidates:
        path=root/'shared/studio_shared.py'
        if path.is_file():
            spec=importlib.util.spec_from_file_location('owtics_terms_shared',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
    return None
def correct(text):
    m=shared()
    return m.correct(text) if m else text
def corrections():
    m=shared()
    return m.corrections() if m else {}
