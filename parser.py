import hashlib
import re
from typing import List, Optional

class MarkdownNode:
    def __init__(self, heading: str, heading_level: int, body: str = ""):
        self.heading = heading
        self.heading_level = heading_level
        self.body_lines: List[str] = []
        if body:
            self.body_lines.append(body)
        self.children: List['MarkdownNode'] = []
        self.content_hash: str = ""

    @property
    def body(self) -> str:
        return "\n".join(self.body_lines).strip()

    def compute_hash(self):
        # Compute SHA-256 using heading + body
        text = self.heading + self.body
        self.content_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()
        for child in self.children:
            child.compute_hash()

    def to_dict(self) -> dict:
        return {
            "heading": self.heading,
            "heading_level": self.heading_level,
            "body": self.body,
            "content_hash": self.content_hash,
            "children": [child.to_dict() for child in self.children]
        }

def parse_markdown(markdown_text: str, document_title: str = "Introduction") -> List[MarkdownNode]:
    lines = markdown_text.splitlines()
    root = MarkdownNode(heading="Root", heading_level=0)
    stack = [root]
    in_code_block = False

    for line in lines:
        # Check code block toggle
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            stack[-1].body_lines.append(line)
            continue

        if in_code_block:
            stack[-1].body_lines.append(line)
            continue

        # Look for headings: #, ##, ###, etc.
        heading_match = re.match(r'^(#{1,6})\s+(.*)$', line)
        if heading_match:
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()

            new_node = MarkdownNode(heading=heading_text, heading_level=level)
            while len(stack) > 1 and stack[-1].heading_level >= level:
                stack.pop()
            stack[-1].children.append(new_node)
            stack.append(new_node)
        else:
            stack[-1].body_lines.append(line)

    # Compute hashes for all nodes
    root.compute_hash()

    nodes = []
    # If there is content before the first heading, create an intro/title node
    if root.body:
        intro_node = MarkdownNode(heading=document_title, heading_level=1)
        intro_node.body_lines = root.body_lines
        intro_node.compute_hash()
        nodes.append(intro_node)

    nodes.extend(root.children)
    return nodes
