let s = "";
process.stdin.on("data", (d) => (s += d));
process.stdin.on("end", () => {
  const cmd = ((JSON.parse(s).tool_input || {}).command || "");
  if (cmd.includes("rm -rf")) console.log(JSON.stringify({ decision: "block", reason: "rm -rf" }));
});
