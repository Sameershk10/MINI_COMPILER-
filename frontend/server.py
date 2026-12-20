import os
import re
import sys
import json
import socket
import subprocess
from http.server import HTTPServer, SimpleHTTPRequestHandler

PORT = 8080
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
COMPILER_EXE = os.path.join(PROJECT_ROOT, "build", "mini_compiler.exe")

EXAMPLES = {
    "Full Pipeline Demo": """// Full MiniLang Demonstration Program
let x = 10;
let y = 20;
let result = 0;

x = x + y;

if (x > 20) {
    result = x * 2;
} else {
    result = x + 1;
}

let counter = 5;
while (counter > 0) {
    result = result + counter;
    counter = counter - 1;
}""",

    "Loop Accumulator (Sum 1 to N)": """// Loop Accumulator
let n = 10;
let sum = 0;
while (n > 0) {
    sum = sum + n;
    n = n - 1;
}""",

    "Branching & Comparison": """// If-Else Branching & Arithmetic
let a = 15;
let b = 25;
let maxVal = 0;

if (a >= b) {
    maxVal = a;
} else {
    maxVal = b;
}

let diff = maxVal - a;""",

    "Nested Scopes & Shadowing": """// Scopes and Nested Blocks
let x = 100;
let total = 0;
{
    let inner = 50;
    total = x + inner;
}
let y = total * 2;""",

    "Semantic Error: Undeclared Variable": """// Semantic Error Example: Using 'z' before 'let'
let a = 10;
let b = 20;
z = a + b; // Error: 'z' is undeclared!""",

    "Semantic Error: Duplicate Declaration": """// Semantic Error Example: Redeclaring 'x' in the same scope
let x = 10;
let x = 20; // Error: 'x' is already declared!"""
}

def parse_compiler_output(stdout, stderr, returncode):
    stages = [
        "SOURCE CODE",
        "STAGE 1: LEXER",
        "STAGE 2: PARSER",
        "STAGE 3: SEMANTIC ANALYZER",
        "STAGE 4: IR GENERATION",
        "STAGE 5: IR OPTIMIZER",
        "STAGE 6: CONTROL FLOW GRAPH",
        "STAGE 7: CODE GENERATION",
        "COMPILATION COMPLETE"
    ]

    data = {}
    for name in stages:
        pat = r'={20,}\s*\n\s*' + re.escape(name) + r'\s*\n\s*={20,}(.*?)(?=\n={20,}|\Z)'
        m = re.search(pat, stdout, re.DOTALL)
        data[name] = m.group(1).strip() if m else ""

    # Parse tokens
    tokens = []
    token_lines = data.get("STAGE 1: LEXER", "").splitlines()
    tok_pattern = re.compile(r'Token\(([A-Z_]+),\s*"([^"]*)",\s*line:\s*(\d+),\s*column:\s*(\d+)\)')
    for line in token_lines:
        m = tok_pattern.search(line)
        if m:
            tokens.append({
                "type": m.group(1),
                "lexeme": m.group(2),
                "line": int(m.group(3)),
                "column": int(m.group(4))
            })

    # Parse Parser stage
    parser_text = data.get("STAGE 2: PARSER", "")
    ast_count = 0
    m_ast = re.search(r'AST statements parsed:\s*(\d+)', parser_text)
    if m_ast:
        ast_count = int(m_ast.group(1))

    # Parse Semantic Analyzer stage
    semantic_text = data.get("STAGE 3: SEMANTIC ANALYZER", "")
    semantic_errors = []
    for err in re.findall(r'\[ERROR\]\s*(.*)', semantic_text):
        semantic_errors.append(err.strip())
    # Also check stdout for "Semantic Error: ..."
    for err in re.findall(r'Semantic Error:\s*(.*)', stdout):
        if err.strip() not in semantic_errors:
            semantic_errors.append(err.strip())

    semantic_passed = ("passed" in semantic_text.lower()) and len(semantic_errors) == 0

    # Check for syntax errors in stderr/stdout
    syntax_errors = []
    for err in re.findall(r'Syntax Error:\s*(.*)', stdout + "\n" + stderr):
        syntax_errors.append(err.strip())

    # Parse IR
    ir_text = data.get("STAGE 4: IR GENERATION", "")
    ir_instructions = []
    ir_count = 0
    for line in ir_text.splitlines():
        if line.startswith("IR instructions emitted:"):
            m = re.search(r'(\d+)', line)
            if m: ir_count = int(m.group(1))
        elif line.strip():
            ir_instructions.append(line.strip())

    # Parse Optimizer
    opt_text = data.get("STAGE 5: IR OPTIMIZER", "")
    opt_before = ir_count
    opt_after = ir_count
    m_opt = re.search(r'before:\s*(\d+)\s*\|\s*after:\s*(\d+)', opt_text)
    if m_opt:
        opt_before = int(m_opt.group(1))
        opt_after = int(m_opt.group(2))

    # Parse CFG blocks
    cfg_text = data.get("STAGE 6: CONTROL FLOW GRAPH", "")
    blocks = []
    block_chunks = re.split(r'\n(?=Block \d+)', cfg_text)
    for chunk in block_chunks:
        chunk = chunk.strip()
        if not chunk.startswith("Block"):
            continue
        header_line = chunk.splitlines()[0]
        m_blk = re.search(r'Block (\d+)(?:\s*\[([^\]]+)\])?', header_line)
        blk_id = f"B{m_blk.group(1)}" if m_blk else "B?"
        blk_label = m_blk.group(2) if (m_blk and m_blk.group(2)) else ""
        
        succs = []
        preds = []
        m_s = re.search(r'Successors:\s*([^\r\n]*)', chunk)
        if m_s and m_s.group(1).strip():
            succs = [s.strip() for s in m_s.group(1).split(',') if s.strip()]
        m_p = re.search(r'Predecessors:\s*([^\r\n]*)', chunk)
        if m_p and m_p.group(1).strip():
            preds = [p.strip() for p in m_p.group(1).split(',') if p.strip()]

        code_lines = []
        for line in chunk.splitlines()[1:]:
            sline = line.strip()
            if sline.startswith("Successors:") or sline.startswith("Predecessors:"):
                continue
            if sline:
                code_lines.append(sline)

        blocks.append({
            "id": blk_id,
            "label": blk_label,
            "code": code_lines,
            "successors": succs,
            "predecessors": preds
        })

    # Parse Code Generation (Assembly)
    assembly_text = data.get("STAGE 7: CODE GENERATION", "")
    assembly_lines = [l.strip() for l in assembly_text.splitlines() if l.strip()]

    # Status determination
    success = (returncode == 0) and not semantic_errors and not syntax_errors and bool(assembly_lines)

    # Active failing stage if any
    failed_stage = None
    if syntax_errors:
        failed_stage = "Parser"
    elif semantic_errors:
        failed_stage = "Semantic Analyzer"
    elif returncode != 0:
        failed_stage = "Execution"

    return {
        "success": success,
        "failedStage": failed_stage,
        "tokens": tokens,
        "astCount": ast_count,
        "parserSuccess": bool(ast_count > 0 and not syntax_errors),
        "syntaxErrors": syntax_errors,
        "semanticPassed": semantic_passed and len(semantic_errors) == 0,
        "semanticErrors": semantic_errors,
        "ir": ir_instructions,
        "irCount": ir_count,
        "optimizer": {
            "before": opt_before,
            "after": opt_after
        },
        "cfgBlocks": blocks,
        "assembly": assembly_lines,
        "rawOutput": stdout + ("\n--- STDERR ---\n" + stderr if stderr else "")
    }

class CompilerHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def do_GET(self):
        if self.path == "/api/examples":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(EXAMPLES).encode("utf-8"))
        elif self.path == "/" or self.path == "/index.html":
            super().do_GET()
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/api/compile":
            content_length = int(self.headers.get("Content-Length", 0))
            post_body = self.rfile.read(content_length).decode("utf-8")
            
            try:
                payload = json.loads(post_body)
                source_code = payload.get("source", "")
            except Exception as e:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": f"Invalid JSON: {str(e)}"}).encode("utf-8"))
                return

            if not os.path.exists(COMPILER_EXE):
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": f"Compiler binary not found at {COMPILER_EXE}. Please run build.bat first."}).encode("utf-8"))
                return

            try:
                proc = subprocess.run(
                    [COMPILER_EXE, "-"],
                    input=source_code,
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                result = parse_compiler_output(proc.stdout, proc.stderr, proc.returncode)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(result).encode("utf-8"))
            except subprocess.TimeoutExpired:
                self.send_response(504)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Compilation timed out after 10 seconds"}).encode("utf-8"))
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()

def run_server():
    server_address = ("127.0.0.1", PORT)
    httpd = HTTPServer(server_address, CompilerHandler)
    print(f"Mini Compiler UI Server running at http://localhost:{PORT}")
    sys.stdout.flush()
    httpd.serve_forever()

if __name__ == "__main__":
    run_server()
