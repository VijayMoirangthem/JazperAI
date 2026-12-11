"""Local knowledge index: a searchable SQLite copy of Gmail, Drive and Calendar text, for instant, offline, private search.

Design: docs/openjarvis-adoption/B1-knowledge-index.md. The pipeline/search ideas follow OpenJarvis connectors + HybridSearch
(Apache-2.0); the code is ours. Gmail/Drive stay the source of truth; this is a read-only copy that falls back to live calls when missing or stale.
"""
