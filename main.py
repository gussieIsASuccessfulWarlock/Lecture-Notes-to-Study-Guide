import os
import base64
import re
import json
import anthropic
from dotenv import load_dotenv

load_dotenv()

client = anthropic.Anthropic(
    api_key=os.getenv("ANTHROPIC_API_KEY")
)

# --- Discover days from PDFs ---

days = {}

for i in os.listdir("pdfs"):
    if re.match(r"^d\d+\.pdf$", i):
        day_num = int(re.match(r"^d(\d+)\.pdf$", i).group(1))
        days[day_num] = {
            "pretty_name": f"Day {day_num}",
            "pdf": i,
            "images": []
        }

print(f"Found {len(days)} days of notes to process.")

# --- Convert PDFs to PNGs ---

for day_num, day_data in days.items():
    os.makedirs(f"pngs/{day_num}", exist_ok=True)
    os.system(f"pdftoppm -png pdfs/{day_data['pdf']} pngs/{day_num}/{day_num}")
    for i in os.listdir(f"pngs/{day_num}"):
        if i.endswith(".png"):
            new_name = i.replace(f"{day_num}-", "")
            if new_name != i:
                os.rename(f"pngs/{day_num}/{i}", f"pngs/{day_num}/{new_name}")
    # Sort images numerically so pages are in order
    days[day_num]["images"] = sorted(
        os.listdir(f"pngs/{day_num}"),
        key=lambda x: int(x.replace(".png", ""))
    )

print(f"Converted {len(days)} PDFs to {sum(len(images) for images in days.values())} PNGs")
# --- Tool definitions ---

tools = [
    {
        "name": "create_python_graph",
        "description": (
            "Execute Python/matplotlib code to create a graph image. "
            "Do NOT call plt.savefig() or plt.show() in your code -- the system saves the figure automatically. "
            "Just build the plot using plt and numpy."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python code using matplotlib to create a graph. Do NOT call plt.savefig() or plt.show()."
                },
                "output_file": {
                    "type": "string",
                    "description": "Filename for the saved PNG image (e.g., 'scatter_plot.png')"
                }
            },
            "required": ["code", "output_file"],
        },
    },
    {
        "name": "list_existing_notes",
        "description": "Lists all previously generated study guide notes. Use this to see which days have already been processed.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "read_existing_note",
        "description": "Reads the content of a previously generated study guide note for a specific day. Use this to reference material from other days for continuity.",
        "input_schema": {
            "type": "object",
            "properties": {
                "day": {
                    "type": "integer",
                    "description": "The day number to read notes for"
                }
            },
            "required": ["day"],
        },
    },
    {
        "name": "view_graph",
        "description": (
            "Views a graph image that has been previously created. "
            "You MUST call this after every create_python_graph to review your own output. "
            "Check for: lack of color, poor design, overlapping text, bad spacing, or missing labels. "
            "If the graph doesn't look visually impressive, recreate it with improvements."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "file": {
                    "type": "string",
                    "description": "The filename of the graph image to view (e.g., 'scatter_plot.png')"
                }
            },
            "required": ["file"],
        },
    },
    {
        "name": "validate_katex",
        "description": (
            "Validates KaTeX expressions in your markdown notes. "
            "Call this with your complete markdown output BEFORE returning it in <notes> tags. "
            "It extracts all inline ($$...$$) and block KaTeX expressions and checks each one for syntax errors. "
            "Fix any reported errors before finalizing your notes."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "markdown": {
                    "type": "string",
                    "description": "The full markdown content containing KaTeX expressions to validate"
                }
            },
            "required": ["markdown"],
        },
        "cache_control": {"type": "ephemeral"},
    }
]

# --- Tool implementations ---

def run_tool(name, tool_input, current_day=None):
    if name == "create_python_graph":
        output_dir = f"outputs/images"
        os.makedirs(output_dir, exist_ok=True)
        output_file = os.path.basename(tool_input["output_file"])
        output_path = os.path.join(output_dir, output_file)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        # Execute matplotlib code in isolated namespace
        exec_namespace = {}
        setup_code = (
            "import matplotlib\n"
            "matplotlib.use('Agg')\n"
            "import matplotlib.pyplot as plt\n"
            "import numpy as np\n"
            "import scipy\n"
            "import scipy.stats\n"
            "import scipy.linalg\n"
            "import pandas as pd\n"
            "import seaborn as sns\n"
            "from mpl_toolkits.mplot3d import Axes3D\n"
        )
        try:
            exec(setup_code, exec_namespace)
            exec(tool_input["code"], exec_namespace)
            # Auto-save the figure
            exec_namespace["plt"].savefig(output_path, dpi=200, bbox_inches="tight", facecolor="white")
            exec_namespace["plt"].close("all")
            return {"status": "created", "file": f"images/{output_file}"}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    elif name == "list_existing_notes":
        os.makedirs("outputs", exist_ok=True)
        notes = []
        for f in sorted(os.listdir("outputs")):
            if f.endswith(".md") and f != "table of contents.md":
                day_num = f.replace(".md", "")
                notes.append({"day": int(day_num), "file": f})
        return {"status": "listed", "notes": notes}

    elif name == "read_existing_note":
        day = tool_input["day"]
        filepath = f"outputs/{day}.md"
        if os.path.exists(filepath):
            content = open(filepath, "r").read()
            # Truncate if too long to avoid token limits
            if len(content) > 10000:
                content = content[:10000] + "\n... [truncated]"
            return {"status": "read", "day": day, "content": content}
        else:
            return {"status": "error", "error": f"No notes found for day {day}"}
    
    elif name == "view_graph":
        file = tool_input["file"]
        # Handle both "images/foo.png" and "foo.png" inputs
        if file.startswith("images/"):
            filepath = f"outputs/{file}"
        else:
            filepath = f"outputs/images/{file}"
        if os.path.exists(filepath):
            return {
                "content": [
                    {
                        "type": "image",
                        "data": base64.b64encode(open(filepath, "rb").read()).decode("utf-8"),
                        "mimeType": "image/png",
                    }
                ]
            }
        else:
            return {"status": "error", "error": f"No graph found for file {file}"}

    elif name == "validate_katex":
        markdown = tool_input["markdown"]
        # Extract KaTeX expressions: inline $$...$$ and block math
        expressions = []
        # Inline: $$...$$  (non-greedy, single line)
        for m in re.finditer(r'\$\$(.+?)\$\$', markdown):
            expressions.append({"expr": m.group(1), "pos": m.start(), "type": "inline"})
        # Block: fenced or standalone math blocks (multi-line between $$ delimiters or \begin{aligned} etc.)
        for m in re.finditer(r'\$\$\n(.*?)\n\$\$', markdown, re.DOTALL):
            expressions.append({"expr": m.group(1), "pos": m.start(), "type": "block"})
        # Standalone \begin{...}...\end{...} blocks not wrapped in $$
        for m in re.finditer(r'(\\begin\{[^}]+\}.*?\\end\{[^}]+\})', markdown, re.DOTALL):
            # Avoid duplicates from $$ blocks
            if not any(m.start() > e["pos"] and m.end() <= e["pos"] + len(e["expr"]) + 10 for e in expressions):
                expressions.append({"expr": m.group(1), "pos": m.start(), "type": "block"})

        if not expressions:
            return {"status": "ok", "message": "No KaTeX expressions found to validate"}

        # Validate each expression using the katex npm package
        import subprocess
        errors = []
        for expr_info in expressions:
            expr = expr_info["expr"].strip()
            if not expr:
                continue
            # Use katex CLI to parse; it exits non-zero on error
            try:
                result = subprocess.run(
                    ["node", "-e",
                     f"const katex = require('katex'); try {{ katex.renderToString({json.dumps(expr)}, {{throwOnError: true, displayMode: {str(expr_info['type'] == 'block').lower()}}}); console.log('OK'); }} catch(e) {{ console.error(e.message); process.exit(1); }}"],
                    capture_output=True, text=True, timeout=5,
                    cwd=os.path.dirname(os.path.abspath(__file__))
                )
                if result.returncode != 0:
                    # Extract a context snippet around the expression
                    line_num = markdown[:expr_info["pos"]].count('\n') + 1
                    errors.append({
                        "line": line_num,
                        "expression": expr[:100] + ("..." if len(expr) > 100 else ""),
                        "error": result.stderr.strip()
                    })
            except subprocess.TimeoutExpired:
                errors.append({
                    "expression": expr[:100],
                    "error": "Validation timed out"
                })

        if errors:
            return {"status": "errors", "count": len(errors), "total_expressions": len(expressions), "errors": errors}
        return {"status": "ok", "message": f"All {len(expressions)} KaTeX expressions are valid"}

    return {"error": f"Unknown tool: {name}"}

# --- Console logging ---

def log_response(response):
    """Print the model's reasoning and tool calls to the console."""
    for block in response.content:
        if block.type == "text":
            # Extract and display scratchpad reasoning
            scratchpad_match = re.search(r"<scratchpad>(.*?)</scratchpad>", block.text, re.DOTALL)
            if scratchpad_match:
                print(f"  [Reasoning]\n{scratchpad_match.group(1).strip()}")
            # Show any text outside the tags (brief preview)
            remaining = re.sub(r"<scratchpad>.*?</scratchpad>", "", block.text, flags=re.DOTALL)
            remaining = re.sub(r"<notes>.*?</notes>", "", remaining, flags=re.DOTALL).strip()
            if remaining:
                preview = remaining[:200] + ("..." if len(remaining) > 200 else "")
                print(f"  [Text] {preview}")
            # Note if <notes> tag is present
            if "<notes>" in block.text:
                notes_len = len(re.search(r"<notes>(.*?)</notes>", block.text, re.DOTALL).group(1)) if re.search(r"<notes>(.*?)</notes>", block.text, re.DOTALL) else 0
                print(f"  [Notes] {notes_len} chars of markdown")
        elif block.type == "tool_use":
            input_preview = json.dumps(block.input)
            if len(input_preview) > 200:
                input_preview = input_preview[:200] + "..."
            print(f"  [Tool Call] {block.name}({input_preview})")

# --- Build sorted day list ---

array_days = sorted(
    [{"day": day_num, **day_data} for day_num, day_data in days.items()],
    key=lambda x: x["day"]
)

# --- Cache the prompt ---

prompt_text = open("prompts/review-docs-prompt.txt", "r").read()

# --- Process each day ---

os.makedirs("outputs", exist_ok=True)

for idx, day in enumerate(array_days):
    day_num = day["day"]
    print(f"\n{'='*60}")
    print(f"Processing Day {day_num} ({idx+1}/{len(array_days)})...")
    print(f"{'='*60}")

    # Build messages with context instruction + prompt + images
    context_instruction = (
        f"You are processing Day {day_num} lecture notes.\n"
        "If you need to reference material from other days for continuity, "
        "use list_existing_notes to see what's available, then read_existing_note to read them.\n\n"
        "GRAPHICS INSTRUCTIONS:\n"
        "- Create visually stunning 2D and 3D graphics using create_python_graph. Use rich colors, gradients, and polished design.\n"
        "- After EVERY graph you create, call view_graph to review it yourself.\n"
        "- If a graph looks flat, monotone, has overlapping text, bad spacing, or isn't impressive, recreate it with fixes.\n"
        "- Keep iterating until each graphic is a wow factor. These are the centerpiece of the study guide.\n"
        "- Also create original visualizations for concepts that benefit from a visual, even if the original notes didn't have one.\n\n"
    )

    image_content = [
        {
            "type": "text",
            "text": "Here are the screenshots you need to analyze."
        }
    ]

    for image in day["images"]:
        image_data = base64.b64encode(
            open(f"pngs/{day_num}/{image}", "rb").read()
        ).decode("utf-8")
        image_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": image_data,
            },
        })

    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": prompt_text,
                    "cache_control": {"type": "ephemeral"},
                },
                {
                    "type": "text",
                    "text": context_instruction,
                },
            ],
        },
        {
            "role": "user",
            "content": image_content,
        }
    ]

    try:
        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=20000,
            thinking={"type": "adaptive"},
            tools=tools,
            tool_choice={"type": "auto", "disable_parallel_tool_use": False},
            messages=messages,
        )
        log_response(response)

        # Agentic loop: handle tool use (including parallel tool calls)
        while response.stop_reason == "tool_use":
            tool_use_blocks = [block for block in response.content if block.type == "tool_use"]

            tool_results = []
            for tool_use in tool_use_blocks:
                result = run_tool(tool_use.name, tool_use.input, current_day=day_num)
                result_preview = json.dumps(result)
                if len(result_preview) > 200:
                    result_preview = result_preview[:200] + "..."
                print(f"  [Tool Result] {tool_use.name} -> {result_preview}")
                # Results with a "content" array (e.g. images) get translated
                # from Agent SDK format to Messages API format
                if isinstance(result, dict) and isinstance(result.get("content"), list):
                    tool_content = []
                    for block in result["content"]:
                        if block.get("type") == "image":
                            tool_content.append({
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": block["mimeType"],
                                    "data": block["data"],
                                },
                            })
                        else:
                            tool_content.append(block)
                else:
                    tool_content = json.dumps(result)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_use.id,
                    "content": tool_content,
                })

            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})

            response = client.messages.create(
                model="claude-opus-4-6",
                max_tokens=20000,
                thinking={"type": "adaptive"},
                tools=tools,
                tool_choice={"type": "auto", "disable_parallel_tool_use": False},
                messages=messages,
            )
            log_response(response)

        # Extract final text and parse <notes> XML tag
        text_blocks = [block for block in response.content if block.type == "text"]
        if text_blocks:
            raw_text = "\n".join(block.text for block in text_blocks)
            # Parse markdown from <notes> tags
            notes_match = re.search(r"<notes>(.*?)</notes>", raw_text, re.DOTALL)
            if notes_match:
                final_text = notes_match.group(1).strip()
            else:
                print(f"  WARNING: No <notes> tags found for Day {day_num}, saving raw output")
                final_text = raw_text
            with open(f"outputs/{day_num}.md", "w") as f:
                f.write(final_text)
            print(f"  Saved outputs/{day_num}.md ({len(final_text)} chars)")
        else:
            print(f"  WARNING: No text output for Day {day_num}")

    except Exception as e:
        print(f"  ERROR processing Day {day_num}: {e}")
        continue

# --- Generate Table of Contents ---

print(f"\n{'='*60}")
print("Generating table of contents...")
print(f"{'='*60}")

toc_entries = []
output_files = sorted(
    [f for f in os.listdir("outputs") if f.endswith(".md") and f != "table of contents.md"],
    key=lambda f: int(f.replace(".md", ""))
)

for md_file in output_files:
    day_num = md_file.replace(".md", "")
    filepath = f"outputs/{md_file}"
    # Extract first # header as title
    title = f"Day {day_num}"
    with open(filepath, "r") as f:
        for line in f:
            line = line.strip()
            if line.startswith("# "):
                title = line.lstrip("# ").strip()
                break
    toc_entries.append(f"- [Day {day_num}: {title}]({md_file})")

toc_content = "# Table of Contents\n\n" + "\n".join(toc_entries) + "\n"

with open("outputs/table of contents.md", "w") as f:
    f.write(toc_content)

print(f"Created outputs/table of contents.md with {len(toc_entries)} entries")
print("\nDone!")
