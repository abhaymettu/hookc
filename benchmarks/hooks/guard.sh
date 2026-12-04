input=$(cat)
case "$input" in
  *'rm -rf'*) echo '{"decision":"block","reason":"rm -rf"}' ;;
esac
