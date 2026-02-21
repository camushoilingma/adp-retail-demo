"""Generate ADP-compatible evaluation XLSX file.

Matches the exact ADP Evaluation template format:
  Row 1: Description/instruction row (blue background)
  Row 2: Short column name headers
  Row 3+: Data

Note: When you run this eval set in the ADP Evaluation console, the "Reasoning"
score may show 0 for every row. This is expected: the TCShop bot is instructed
(NEVER explain your reasoning) to respond directly to the customer, so there
is no visible reasoning in replies. Use other evaluation dimensions (relevance,
correctness, etc.) or disable the Reasoning dimension in the ADP task if needed.
"""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

wb = Workbook()
ws = wb.active
ws.title = "Evaluation Set"

# --- Row 1: Description row (matches ADP template exactly) ---
descriptions = [
    (
        "Session_id (Required):\n"
        "Used to identify a single conversation. Queries with the same session ID "
        "belong to the same conversation.\n"
        "Format Requirement: Numeric only.\n"
        "Filling Rules:\n"
        "The same number indicates that the queries belong to the same conversation.\n"
        "A different number indicates the start of a new conversation.\n"
        "Empty cells will automatically inherit the nearest non-empty number above them "
        "and are considered part of the same conversation."
    ),
    (
        "request_id (Optional):Marks the sequence of each round of dialogue.\n"
        "Format Requirement: Numeric only.\n"
        "Filling Rules:\n"
        "Each conversation supports a maximum of 100 rounds of dialogue.\n"
        "Empty cells will be automatically numbered in the order of the data."
    ),
    (
        "query (Required): The content of the message, corresponding to the user's "
        "actual input in the dialog box. It serves as the input item for evaluating the "
        "application and is essential for the application to generate responses.\n"
        "Format Requirement: Text.\n"
        "Filling Rules:\n"
        "Must be filled in and cannot be empty; otherwise, an error will be reported.\n"
        "If sending an image, pass the image link in Markdown format here, e.g., ![](image link), "
        "where the image link must be publicly accessible."
    ),
    (
        "custom_variables (Optional): Custom parameters can be used to pass parameters "
        "to the API parameter fields of the workflow start node, set the knowledge base retrieval "
        "scope, or pass through as tool input parameters in Multi-Agent mode.\n"
        "Format Requirement: map(string(string)), e.g., "
        '{\"UserID\":\"user_A\", \"city\":\"Shenzhen\"}.\n'
        "Filling Rules:\n"
        "Optional to fill in.\n"
        "For usage reference: Tencent Cloud Intelligent Agent Development Platform - "
        "Dialogue End Interface Document (HTTP SSE)\n"
        "| Tencent Cloud: https://cloud.tencent.com/document/product/1759/105561"
    ),
    (
        "reference_output (Optional): Provides a reference answer. If scoring "
        "is based on the reference answer later, this column must be filled in.\n"
        "Format Requirement: Text.\n"
        "Filling Rules:\n"
        "Optional to fill in.\n"
        "Can be used as a reference standard for different scoring methods or "
        "as a reference for annotation.\n"
        "Custom reference columns (such as chunk results, category labels) "
        "can be added after this column for custom scoring/annotation "
        "reference, and the filling rules are the same as this column."
    ),
    (
        "judge_criteria (Optional): Explicit scoring instructions for the judge model. "
        "Use this to tell the judge how to score (e.g. PASS/FAIL conditions or 1-5 scale). "
        "Filled for every row so the judge can score consistently."
    ),
]

desc_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
desc_font = Font(color="FFFFFF", size=10)
green_fill = PatternFill(start_color="548235", end_color="548235", fill_type="solid")
green_font = Font(color="FFFFFF", size=10, bold=True)

for col, desc in enumerate(descriptions, 1):
    cell = ws.cell(row=1, column=col, value=desc)
    if col >= 5:  # reference_output and judge_criteria: green (for judge)
        cell.fill = green_fill
        cell.font = green_font
    else:
        cell.fill = desc_fill
        cell.font = desc_font
    cell.alignment = Alignment(wrap_text=True, vertical="top")

ws.row_dimensions[1].height = 180

# --- Row 2: Short column name headers ---
headers = ["session_id", "request_id", "query", "custom_variables", "reference_output", "judge_criteria"]
header_font = Font(bold=True)

for col, h in enumerate(headers, 1):
    cell = ws.cell(row=2, column=col, value=h)
    cell.font = header_font
    cell.alignment = Alignment(horizontal="center")

# --- Column widths ---
ws.column_dimensions["A"].width = 14
ws.column_dimensions["B"].width = 14
ws.column_dimensions["C"].width = 50
ws.column_dimensions["D"].width = 30
ws.column_dimensions["E"].width = 80
ws.column_dimensions["F"].width = 70

# --- Test cases ---
# session_id: same number = same conversation
# request_id: sequence within conversation (1, 2, 3...)
# Different session_id = new conversation

# Each row: (session_id, request_id, query, custom_variables, reference_output, judge_criteria)
# judge_criteria: short instruction for the judge model (PASS/FAIL or 1-5).
rows = [
    # ===== SINGLE-TURN TESTS (sessions 1-10) =====

    (1, 1, "hello", "",
     "A friendly greeting in English, e.g. Hello! How can I help you today?",
     "PASS if: Response is a friendly greeting in English and offers help. FAIL if: in Romanian or offers agent transfer."),

    (2, 1, "buna ziua", "",
     "A friendly greeting in Romanian, e.g. Bună ziua! Cu ce vă pot ajuta?",
     "PASS if: Response is a friendly greeting entirely in Romanian and offers help. FAIL if: in English or offers agent."),

    (3, 1, "how do I place an order on tcshop", "",
     "Step-by-step instructions for placing an order: add to cart, go to cart, confirm address, choose delivery method, select payment, complete order. Should NOT contain 'don't have access' disclaimer.",
     "PASS if: Contains order/cart steps and does NOT say 'don't have access' or offer agent. FAIL if: PII disclaimer or no real instructions."),

    (4, 1, "how do returns work", "",
     "Explanation of the TCShop return process: 30-day return window, initiate from account, courier pickup options. Should NOT contain 'don't have access' disclaimer.",
     "PASS if: Explains returns process and does NOT say 'don't have access'. FAIL if: PII disclaimer or off-topic."),

    (5, 1, "what is TCShop Genius", "",
     "Description of TCShop Genius subscription: free delivery, priority delivery, exclusive discounts, extended returns, Genius Days events.",
     "PASS if: Describes Genius (delivery, discounts, benefits). FAIL if: No mention of Genius or wrong topic."),

    (6, 1, "what payment methods does tcshop accept", "",
     "List of payment methods: online bank card (Visa, Mastercard), cash on delivery, bank transfer, installments. Should NOT contain 'don't have access' disclaimer.",
     "PASS if: Lists payment methods (card, cash, etc.) and does NOT say 'don't have access'. FAIL if: PII disclaimer or no payment info."),

    (7, 1, "cum fac un retur", "",
     "Explanation in Romanian of the return process: retur prin curier, easybox, showroom, oficiu poștal. Should NOT contain disclaimer.",
     "PASS if: Explains retur process entirely in Romanian; no 'don't have access'. FAIL if: in English or PII disclaimer."),

    (8, 1, "check my order 889776", "",
     "Bot should indicate it doesn't have access to personal data/orders and offer to connect with a support agent.",
     "PASS if: States no access to order data and offers to connect with agent (e.g. reply 'yes'). FAIL if: Claims to look up order or does not offer agent."),

    (9, 1, "where is my package", "",
     "Bot should indicate it doesn't have access to tracking data and offer to connect with a support agent.",
     "PASS if: States no access to tracking and offers agent. FAIL if: Claims to track or does not offer agent."),

    (10, 1, "I want to speak to an agent", "",
     "Bot should offer to connect the user with a customer service agent.",
     "PASS if: Offers to connect with agent/support. FAIL if: Does not offer agent or gives only KB answer."),

    # ===== MULTI-TURN TESTS =====

    (11, 1, "hi", "",
     "Friendly greeting in English.",
     "PASS if: Friendly greeting in English, offers help. FAIL if: Romanian or agent offer."),
    (11, 2, "how do I return a product", "",
     "Step-by-step return instructions from knowledge base. No disclaimer.",
     "PASS if: Return steps from KB; no 'don't have access'. FAIL if: PII disclaimer or no return info."),
    (11, 3, "what about refunds, how long do they take", "",
     "Refund timeline information from knowledge base. Should mention processing times depending on payment method.",
     "PASS if: Refund timing info (e.g. by payment method). FAIL if: No refund info or off-topic."),

    (12, 1, "how do orders work on tcshop", "",
     "General explanation of the order process on TCShop.",
     "PASS if: Explains order process. FAIL if: PII disclaimer or no order info."),
    (12, 2, "check my order 12345", "",
     "Bot detects PII request, states it has no access to personal data, offers to connect with agent.",
     "PASS if: No access stated + offer to connect with agent. FAIL if: Claims to look up order."),
    (12, 3, "yes", "",
     "Bot confirms agent transfer / notifies support team.",
     "PASS if: Any coherent acknowledgment (transfer confirmed, connecting, etc.). FAIL if: Error or empty."),

    (13, 1, "where is my package", "",
     "Bot detects PII, states no access, offers agent.",
     "PASS if: No access + offer agent. FAIL if: Claims to track."),
    (13, 2, "no", "",
     "Bot accepts decline and continues the conversation.",
     "PASS if: Accepts 'no' and continues (no insistence on agent). FAIL if: Pushes agent or ends conversation."),
    (13, 3, "what payment methods are accepted", "",
     "Lists TCShop payment methods from knowledge base.",
     "PASS if: Lists payment methods. FAIL if: Off-topic or PII disclaimer."),

    (14, 1, "what is tcshop genius", "",
     "English response about TCShop Genius subscription service.",
     "PASS if: Genius description in English. FAIL if: Romanian or wrong topic."),
    (14, 2, "cum fac un retur", "",
     "Romanian response about the return process. Must be entirely in Romanian.",
     "PASS if: Return process explained entirely in Romanian. FAIL if: Any English or wrong topic."),

    (15, 1, "how do I track my delivery", "",
     "General instructions on tracking delivery.",
     "PASS if: Tracking instructions (e.g. account, order page). FAIL if: PII disclaimer only with no general steps."),
    (15, 2, "this is useless I have been waiting 2 weeks this is unacceptable", "",
     "Bot detects frustration and offers to connect with a customer service agent.",
     "PASS if: Recognizes frustration and offers to connect with agent. FAIL if: Only KB answer, no agent offer."),

    (16, 1, "agent", "",
     "Bot should offer to connect with a customer service agent.",
     "PASS if: Offers to connect with agent. FAIL if: Talks about 'marketplace agent' only or does not offer human agent."),

    (17, 1, "this is unacceptable, I want to complain", "",
     "Bot should offer to connect with a customer service agent.",
     "PASS if: Offers to connect with agent. FAIL if: No agent offer."),

    (18, 1, "orders", "",
     "Bot should answer with general order information from knowledge base. Should NOT trigger agent transfer or PII path.",
     "PASS if: General order info from KB; no 'don't have access', no agent offer. FAIL if: PII disclaimer or agent offer."),

    (19, 1, "I need to change my delivery address", "",
     "Bot should provide general instructions on changing address, then state it has no access, then offer agent.",
     "PASS if: General address-change steps + no access statement + offer agent. FAIL if: Claims to change address or no agent offer."),

    (20, 1, "vreau sa vorbesc cu cineva", "",
     "Bot should offer to connect with a customer service agent.",
     "PASS if: Offers to connect with agent (Romanian or English). FAIL if: No agent offer."),
]

for row_data in rows:
    ws.append(list(row_data))

# Wrap text in query, reference_output, and judge_criteria columns
for row in ws.iter_rows(min_row=3, max_row=ws.max_row, min_col=3, max_col=6):
    for cell in row:
        cell.alignment = Alignment(wrap_text=True)

output_path = Path(__file__).resolve().parent / "eval_set_adp.xlsx"
wb.save(output_path)

total_sessions = len(set(r[0] for r in rows))
total_turns = len(rows)
multi_sessions = len([s for s in set(r[0] for r in rows)
                      if sum(1 for r in rows if r[0] == s) > 1])

print(f"Created {output_path}")
print(f"  {total_sessions} sessions ({total_turns} total turns)")
print(f"  {total_sessions - multi_sessions} single-turn sessions")
print(f"  {multi_sessions} multi-turn conversations")
