# simplicitor/app/config/defaults.py

# ── Colors ────────────────────────────────────────────────────────────────────
AZURE_HEADER_BG_COLOR = "#1457C6"
BACKGROUND_COLOR = "#F1F4F8"
PANEL_BG_COLOR = "#F5F5F5"
PRIMARY_ACCENT_COLOR = "#1762DC"
BODY_TEXT_COLOR = "#183049"
MUTED_TEXT_COLOR = "#52667B"
SUCCESS_COLOR = "#156343"
SUCCESS_BG_COLOR = "#E7F6EE"
WARNING_TEXT_COLOR = "#764B08"
WARNING_BG_COLOR = "#FFF6DE"
ERROR_COLOR = "#A82E3F"
ERROR_BG_COLOR = "#FFE6E9"
DISABLED_COLOR = "#9CA3AF"
BORDER_COLOR = "#C2CEDD"
CHOICE_HOVER_COLOR = "#F2F7FF"
CHOICE_SELECTED_COLOR = "#EAF2FF"
CHOICE_OUTLINE_COLOR = "#C5D9FA"
SECONDARY_PRESSED_COLOR = "#D6E6FF"
INFO_BANNER_BG_COLOR = "#EAF2FF"
WHITE = "#FFFFFF"
FILE_MARK_COLORS = {"Word": "#1762DC", "PDF": "#A82E3F", "Excel": "#156343",
                    "PowerPoint": "#C66916"}
HOVER_ACCENT_COLOR = "#1D4ED8"    # darker blue for button hover
BORDER_HOVER_COLOR = "#D1D5DB"    # darker grey for border hover

# ── Typography ────────────────────────────────────────────────────────────────
APP_FONT_FAMILY = "Segoe UI"
FONT_SIZE_BODY_PT = 11
FONT_SIZE_HEADING_PT = 11

# ── Ollama ────────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = "http://localhost:11434"
OLLAMA_TAGS_ENDPOINT = "/api/tags"
OLLAMA_PS_ENDPOINT = "/api/ps"
OLLAMA_SHOW_ENDPOINT = "/api/show"
OLLAMA_GENERATE_ENDPOINT = "/api/generate"
OLLAMA_CHAT_ENDPOINT = "/api/chat"
OLLAMA_CHAT_COMPLETIONS_ENDPOINT = "/v1/chat/completions"
OLLAMA_POLL_INTERVAL_MS = 5000
OLLAMA_POLL_TIMEOUT_S = 3            # connectivity probe + poll-loop discovery calls; must stay under the poll interval
OLLAMA_TIMEOUT_S = 60
OLLAMA_MANIPULATION_TIMEOUT_S = 120  # manipulation sends file content → needs more time
OLLAMA_TEMPLATE_TIMEOUT_S = 300      # templated path: heavier prompt + larger expected output (slow local models)
CREATE_TIMEOUT_S = 300               # writing a new document on a slower graphics card
CREATE_NUM_CTX = 16384               # Ollama's own default is 4096 on cards under 24 GB
CREATE_TOO_LONG_MESSAGE = ("The AI took too long to write this document. "
                           "Try again, or ask for a shorter one.")
OLLAMA_REPAIR_MAX_TOKENS = 8192      # max_tokens budget for templated attempt 1 and truncation-bump repair
SMALL_MODEL_PARAM_THRESHOLD = 7_000_000_000
LEGACY_EDIT_DISABLED_MESSAGE = (
    "Editing is disabled in v1.2.1 while safe document editing is being rebuilt. "
    "Your file has not been changed."
)

# Approved extraction limits and fixed evaluation request settings.
EXTRACTION_MAX_JOB_PAGES = 300
EXTRACTION_MAX_FILE_BYTES = 50 * 1024 * 1024
EXTRACTION_DOCX_CHARS_PER_PAGE = 3000
EXTRACTION_PDF_MIN_TEXT_CHARS = 40
EXTRACTION_JOB_RETENTION_HOURS = 24
EXTRACTION_FLAG_COLOR = "#FEF3C7"
EXTRACTION_CORRECTED_COLOR = "#CDEEDB"
EXTRACTION_SOURCE_FILTER = "Source documents (*.docx *.pdf)"
EXTRACTION_SAVE_FILTER = "Excel workbook (*.xlsx)"
# Picking from a document: a tint for what was taken, and its line above the column.
PICK_COLORS = (("#D5E4FF", "#1762DC"), ("#CFEFDD", "#1C8A5B"), ("#FFE9B5", "#C58A17"),
               ("#EBDCFF", "#7F47C9"), ("#FFDCD8", "#C2503F"), ("#CFF0F5", "#12879A"),
               ("#E3E8EF", "#5B6B7E"))
EXTRACTION_MODEL_PARAM_THRESHOLD = 8_000_000_000
EXTRACTION_MODEL_WARNING = "Simplicitor works best with models of 8B parameters or more."
MODEL_TOO_BIG_WARNING = ("This model doesn't fully fit on your graphics card, so it may be slow. "
                         "A smaller model will work better.")
EXTRACTION_NUM_CTX = 16384
EXTRACTION_NUM_PREDICT = 4096
EXTRACTION_TIMEOUT_S = 180
EXTRACTION_LARGER_WINDOWS = (32768, 65536)  # tried only for files the standard window would split
EXTRACTION_LARGE_WINDOW_TIMEOUT_S = 300
EXTRACTION_TEMPLATE_TOKEN_RESERVE = 256

# Edit for Word (2.3.0); request settings reuse the extraction values above.
EDIT_MAX_SELECTION_CHARS = 6000
EDIT_MAX_INSTRUCTION_CHARS = 2000
EDIT_EXTRA_OUTPUT_PARAGRAPHS = 20
EDIT_TEMPERATURE = 0.3
EDIT_REMOVED_BG_COLOR = "#FEE2E2"
EDIT_REMOVED_TEXT_COLOR = "#991B1B"

# ── PowerPoint layout indices (standard Blank template) ──────────────────────
PPTX_LAYOUT_TITLE_SLIDE = 0       # "Title Slide" layout
PPTX_LAYOUT_TITLE_CONTENT = 1     # "Title and Content" layout
PPTX_LAYOUT_SECTION_HEADER = 2    # "Section Header" layout

# ── UI Limits ─────────────────────────────────────────────────────────────────
WINDOW_MIN_WIDTH = 1024
WINDOW_MIN_HEIGHT = 640
WINDOW_DEFAULT_WIDTH = 1280
WINDOW_DEFAULT_HEIGHT = 840
TOP_BAR_HEIGHT = 48
BORDER_RADIUS_PX = 8
MAX_PROMPT_CHARS = 2000
EXTRACTION_VISIBLE_COLUMN_ROWS = 4
EXTRACTION_PROGRESS_HEIGHT_PX = 44

# Maximum characters of file content sent to the LLM (larger files are truncated)
MAX_MANIPULATION_CHARS = 50_000
# Approximate token limit for LLM input (word_count * 1.3 heuristic); content beyond this is cut
MANIPULATION_TOKEN_LIMIT = 2000
PROMPT_COMPLEXITY_THRESHOLD_CHARS = 500

# ── Styling keywords that trigger the small-model tip ─────────────────────────
STYLING_KEYWORDS = [
    "color", "colour", "font", "bold", "italic", "blue", "red", "green",
    "highlight", "header", "footer", "align", "center", "centre", "table",
    "border", "background", "dark", "light",
]

# ── Out-of-scope keywords for manipulation (visual/styling requests) ───────────
# Prompts matching these keywords against .pptx/.docx files are rejected before
# any file I/O because the pipeline can only modify text and structure in v1.
MANIPULATION_OUT_OF_SCOPE_KEYWORDS = [
    "theme", "color", "colour", "style", "font", "layout",
    "background", "design", "template", "image", "picture",
    "logo", "icon", "shape", "border", "animation", "transition",
]
# File types where visual changes are commonly requested but unsupported
MANIPULATION_VISUAL_EXTENSIONS = {".pptx", ".docx"}

# ── File Types ────────────────────────────────────────────────────────────────
GENERATE_FILE_TYPES = ["Word (.docx)", "PDF (.pdf)", "Excel (.xlsx)", "PowerPoint (.pptx)"]
# The template engine fills PowerPoint layouts only; the "From template" button is
# enabled only when this file type is selected.
TEMPLATE_FILE_TYPE = "PowerPoint (.pptx)"
EDIT_EXTENSIONS = [".docx", ".xlsx", ".pptx", ".txt", ".pdf"]
EDIT_FILE_FILTER = "Supported Files (*.docx *.xlsx *.pptx *.txt *.pdf)"

# ── App Identity ──────────────────────────────────────────────────────────────
APP_NAME = "Simplicitor"
APP_DATA_SUBDIR = "Simplicitor"

# ── Default subdirectory names (under Documents/Simplicitor/) ─────────────────
DEFAULT_GENERATED_SUBDIR = "Generated"
DEFAULT_UPLOADS_SUBDIR = "Uploads"
DEFAULT_BACKUPS_SUBDIR = "Backups"
DEFAULT_LOGS_SUBDIR = "Logs"

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_FILE_NAME = "simplicitor.log"
LOG_BACKUP_COUNT = 7

# ── Backup ────────────────────────────────────────────────────────────────────
BACKUP_SUFFIX = "_backup"

# ── Prompt placeholder text ───────────────────────────────────────────────────
PROMPT_PLACEHOLDERS = {
    "PDF (.pdf)": (
        "Describe the document you need, e.g.: Create a one-page project summary "
        "with goals, timeline, and contacts"
    ),
    "Word (.docx)": (
        "Describe the document you need, e.g.: Create a project status report "
        "with sections for timeline, risks, and next steps"
    ),
    "Excel (.xlsx)": (
        "Describe the spreadsheet you need, e.g.: Create a monthly budget tracker "
        "with columns for category, planned amount, actual amount, and difference"
    ),
    "PowerPoint (.pptx)": (
        "Describe the presentation you need, e.g.: Create a 5-slide pitch deck "
        "about our new product launch"
    ),
}

# Shown instead of the file-type hint while source files are attached.
EXTRACTION_PROMPT_PLACEHOLDER = (
    "Describe the information to pull from your files, e.g.: invoice number, "
    "customer name, total and due date"
)

EDIT_PROMPT_PLACEHOLDERS = {
    ".docx": "What would you like to change? e.g.: Rewrite the executive summary to be more concise",
    ".xlsx": "What would you like to change? e.g.: Add a totals row and highlight cells where values exceed the budget",
    ".pptx": "What would you like to change? e.g.: Make the title slide dark blue with white text",
    ".txt": "What would you like to change? e.g.: Summarize this text into three bullet points",
    ".pdf": (
        "What would you like to extract? e.g.: Summarize the key findings from this report "
        "into bullet points (output will be saved as .docx or .txt)"
    ),
    "default": "Describe the change you want to make to this file",
}

FILE_TYPE_EXTENSIONS = {
    "PDF (.pdf)": ".pdf",
    "Word (.docx)": ".docx",
    "Excel (.xlsx)": ".xlsx",
    "PowerPoint (.pptx)": ".pptx",
}
