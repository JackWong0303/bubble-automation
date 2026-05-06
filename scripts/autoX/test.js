auto.waitFor();
console.show();

toast("Running from VS Code");

let nodes = textMatches(/.+/).find();
console.log("nodes=" + nodes.length);

for (let i = 0; i < Math.min(nodes.length, 50); i++) {
  let text = nodes[i].text();
  if (text) console.log(i + ": " + text);
}
