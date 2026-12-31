"""Only source trees supply code. All writable paths are derived from this checkout."""
from pathlib import Path

CODE = Path(__file__).resolve().parent
PIPELINE = CODE.parent
REPO = PIPELINE.parent
SUPPORT = PIPELINE / 'support'
CONFIG = PIPELINE / 'config'
PROMPTS = PIPELINE / 'prompts'
UI = PIPELINE / 'ui'
STUDIES = REPO / 'studies'
PRIVATE = REPO / '.secrets'
RUNTIME = REPO / 'var'
STATE = RUNTIME / 'state'
INPUTS = RUNTIME / 'inputs'
DASHBOARD = RUNTIME / 'dashboard'
