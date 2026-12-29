#!/bin/sh
# Refresh ChatbotX's cached tool list for the pencil_erp MCP server ("Get Tools" in the UI).
# The worker builds each tool's description and input schema from "AIMCPServer"."availableTools",
# not from the live server, so run this after every erp-mcp change to a tool description or schema.
# Usage: sh tenant-config/scripts/refresh-mcp-tools.sh   (from /root/chatbot, project chatbotx)
set -e
cd "$(dirname "$0")/../.."
SERVER_NAME=pencil_erp
BACKUP=/root/backup/mcp-tools-$(date +%Y%m%d-%H%M%S).json
PSQL='psql -U $POSTGRES_USER -d $POSTGRES_DB -At'

docker exec chatbotx-postgres-1 sh -c "$PSQL -c \"select \\\"availableTools\\\" from \\\"AIMCPServer\\\" where name='$SERVER_NAME'\"" < /dev/null > "$BACKUP"
echo "backup: $BACKUP"

TOOLS=$(docker compose -p chatbotx exec -T erp-mcp node --input-type=module - <<'JS'
const response = await fetch("http://localhost:8080/mcp", {
  method: "POST",
  headers: {
    authorization: `Bearer ${process.env.MCP_TOKEN}`,
    "content-type": "application/json",
    accept: "application/json, text/event-stream",
  },
  body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
})
const { result } = await response.json()
// Same shape the builder stores when "Get Tools" is pressed (AI SDK dynamic tools).
const tools = Object.fromEntries(result.tools.map((tool) => [tool.name, {
  type: "dynamic",
  metadata: { toolName: tool.name, clientName: "ai-sdk-mcp-client", annotations: tool.annotations ?? {} },
  description: tool.description ?? "",
  inputSchema: { jsonSchema: tool.inputSchema },
}]))
console.log(JSON.stringify(tools))
JS
)
[ -n "$TOOLS" ] || { echo "no tools returned"; exit 1; }

printf '%s' "update \"AIMCPServer\" set \"availableTools\" = \"availableTools\" || \$t\$$TOOLS\$t\$::jsonb, \"updatedAt\" = now() where name='$SERVER_NAME' returning jsonb_array_length(jsonb_path_query_array(\"availableTools\", '\$.keyvalue()'));" \
  | docker exec -i chatbotx-postgres-1 sh -c "$PSQL"
