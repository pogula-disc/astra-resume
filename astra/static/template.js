"use strict";
// The server assigns the same paragraph roles used by the Word and PDF writers.
function renderResume(container, paragraphs) {
  const content = document.createDocumentFragment();
  for (const [line, kind] of paragraphs) {
    const node = document.createElement(kind==="name"?"h1":kind==="section"?"h2":"p");
    node.className = "resume-" + kind;
    node.textContent = line;
    content.append(node);
  }
  container.classList.add("resumeSheet");
  container.replaceChildren(content);
}
