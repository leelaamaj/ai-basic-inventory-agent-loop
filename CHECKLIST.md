# 4Geeks checklist and verification

Checklist order follows the [4Geeks assignment](https://learn.4geeks.com/main-cohort/miami-ft-ai-engineering-4/syllabus/backend-development-with-coding-agents-miami/project/ai-basic-inventory-agent-loop?moduleId=4). Automated tests use temporary CSV files and scripted model replies. The live CLI check used a separate temporary inventory and the configured Groq model.

| # | Checklist item | Evidence |
| --- | --- | --- |
| 1 | FastAPI stores inventory in `products.csv` | `test_persists_across_app_lifespans` reads the file and reopens it with a fresh app. |
| 2 | GET returns the full product list | `test_workflow_and_threshold` checks both products and their fields. |
| 3 | POST adds a name, quantity, and unit | `test_workflow_and_threshold` checks the 201 response and generated ID. |
| 4 | PATCH applies positive and negative deltas | `test_workflow_and_threshold` checks deliveries, fractional sales, and exact depletion. |
| 5 | GET alerts supports an adjustable threshold of 10 by default | `test_workflow_and_threshold` checks both thresholds and the equality boundary. |
| 6 | Status codes and error messages describe failures | `test_invalid_new_product` and `test_errors_leave_stock_intact` check 404, 409, and 422. |
| 7 | Tools have names, descriptions, and typed parameters | `test_tool_interfaces` checks the four function definitions and their schemas. |
| 8 | Agent implements Observe, Think, Act, Update, Repeat | `test_multi_step_history_and_append_only_log` exercises two sequential tool rounds. |
| 9 | Session history stays in memory | The history test inspects the next turn's request. The live CLI resolves “that product.” |
| 10 | Agent dispatches the selected tool and injects its result | The history test runs calls against FastAPI and inspects matched tool result IDs and contents. |
| 11 | The loop ends on a final answer | The history test checks final text and the number of model rounds. |
| 12 | Terminal accepts input and prints responses | Run `python agent.py` after starting the API and type `exit` when finished. |
| 13 | All four event types append to the conversation log | The history test checks user, request, tool result, and answer rows in order. |
| 14 | The log has all required fields | The history test checks the exact header and parses every timestamp. |
| 15 | Log persists between sessions | The history test and CLI relaunch compare the existing file prefix before and after appending. |
| 16 | API starts first and both commands are documented | The README lists both commands. The CLI reports the missing API and exits when run first. |
| 17 | Agent loop is written in Python without a framework | Read `InventoryAgent.reply` and the dependencies in `pyproject.toml`. |
| 18 | All four endpoints return correct results | `test_workflow_and_threshold` and `test_preview_and_openapi` exercise the routes and API schema. |
| 19 | Products survive a server restart | The API persistence test reopens its CSV. The CLI smoke check also stops and restarts Uvicorn. |
| 20 | Agent evaluation covers the complete loop | The history test exercises two tool rounds followed by a final reply. |
| 21 | Tools are reliable and typed | The tool interface test inspects schemas. The Groq smoke check exercises all four tools. |
| 22 | Each chosen tool reaches the correct endpoint | The history test sends tool calls to the real handlers. The timeout test asserts the exact PATCH request. |
| 23 | Tool result returns to the model before its next iteration | The history test checks a snapshot of the next model request, including its result and call ID. |
| 24 | Every event has all four CSV fields | The history test reads the CSV through `DictReader` and checks event categories and timestamps. |
| 25 | Multiple sessions keep the log append-only | The history test compares byte prefixes and verifies the new session starts with fresh context. |
| 26 | At least one multi-step interaction works | The history test and live CLI use a single request to add oat milk and then check alerts. |
| 27 | The evaluated loop uses plain Python | The only model integration is the official SDK call. Tool dispatch, history, and logging are in `agent.py`. |
