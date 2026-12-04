cmd=$(jq -r '.tool_input.command // ""')
case "$cmd" in
  *'rm -rf'*) echo '{"decision":"block","reason":"rm -rf"}' ;;
esac
