"""Tool definitions — search_datasets + execute_code + ask_user (strict mode)."""

from __future__ import annotations

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_datasets",
            "strict": True,
            "description": (
                "Search the pre-cached local database AND online public sources for datasets. "
                "Returns structured results with metadata, standardization status, and availability. "
                "ALWAYS call this FIRST when the user requests data — before execute_code. "
                "Supports natural language queries, specific IDs (GSE/SRP/TCGA), "
                "and structured filters (organism, disease, tissue, data type). "
                "Results include dataset title, sample count, disease/tissue tags, "
                "and whether expression/survival/clinical data is available."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query in English. Can be natural language ('liver cancer survival data') or a specific ID ('GSE39582').",
                    },
                    "organism": {
                        "type": "string",
                        "enum": ["human", "mouse", "any"],
                        "description": "Species filter. Default: any.",
                    },
                    "data_type": {
                        "type": "string",
                        "enum": ["rnaseq_counts", "microarray", "single_cell", "multi_omics", "any"],
                        "description": "Data type filter. Default: any.",
                    },
                    "has_survival": {
                        "type": "boolean",
                        "description": "Only return datasets with survival/outcome data.",
                    },
                    "has_expression": {
                        "type": "boolean",
                        "description": "Only return datasets with gene expression data.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max results to return. Default: 20, max: 50.",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_code",
            "strict": True,
            "description": """Run Python/R/Bash in a sandbox with internet access.
All sandbox functions are auto-imported (NO import needed). Full API reference in system prompt tool_docs section.
Paths via os.environ: WORKSPACE, SHARED, GLOBAL, ANNOTATIONS. Output files → WORKSPACE/outputs/

Key functions: search_geo, get_geo_info, download_geo, parse_geo_expression, export_dataset,
list/search_xena/cbio/gdc, auto_convert_ids, check/copy/save_data_pool, web_search, etc.

CRITICAL: Each call runs in a FRESH environment — variables do NOT persist.
Save to files (outputs/ or SHARED/) to pass data between calls.
Do NOT print large DataFrames — write to file, print shape + head only.""",
            "parameters": {
                "type": "object",
                "properties": {
                    "language": {
                        "type": "string",
                        "enum": ["python", "r", "bash"],
                        "description": "Programming language.",
                    },
                    "code": {
                        "type": "string",
                        "description": "Code to execute.",
                    },
                },
                "required": ["language", "code"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_user",
            "strict": True,
            "description": """Present structured options to the user and wait for their selection.
Use when you find multiple candidate datasets or approaches and want the user to choose.
The conversation pauses until the user responds.
When NOT to use: if the request is specific (e.g. "download GSE20685"), just execute.""",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The question to display above the options.",
                    },
                    "options": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string", "description": "Unique identifier, e.g. GSE ID."},
                                "title": {"type": "string", "description": "Short title."},
                                "description": {"type": "string", "description": "Brief description (1-2 sentences)."},
                                "tags": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "description": "Key attributes as short labels.",
                                },
                            },
                            "required": ["id", "title", "description", "tags"],
                            "additionalProperties": False,
                        },
                        "description": "List of options for the user to choose from.",
                    },
                    "allow_multiple": {
                        "type": "boolean",
                        "description": "Whether user can select multiple options. Default true.",
                    },
                },
                "required": ["question", "options", "allow_multiple"],
                "additionalProperties": False,
            },
        },
    },
]
