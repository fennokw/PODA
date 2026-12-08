"""Compatibility import: all semantic recall is owned by the Brain module.

The module alias preserves existing API imports, test doubles, and plugins
without a second implementation or independent cognitive policy.
"""
import sys
from ..brain import retrieval as _brain_retrieval
sys.modules[__name__] = _brain_retrieval
