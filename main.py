import streamlit as st
import os
import re
import json
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_community.graphs import Neo4jGraph

load_dotenv()

graph = Neo4jGraph(
    url=os.getenv("NEO4J_URI"),
    username=os.getenv("NEO4J_USERNAME"),
    password=os.getenv("NEO4J_PASSWORD")
)

llm = ChatGroq(
    groq_api_key=os.getenv("groq_api_key"),
    model="llama-3.1-8b-instant",
    temperature=0
)

NODE_TYPES = {"Company", "Product", "Service", "Region"}
REL_TYPES = {"OPERATES", "OFFERS", "LAUNCHED", "ACQUIRED"}

# Helper functions
def clean(text):
    return re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')

def create_id(label, name):
    return f"{label.lower()}_{clean(name)}"

def extract_json(text):
    prompt = f"""
Extract a knowledge graph from the text.

Return ONLY valid JSON in this format:

{{
  "nodes": [
    {{"id": "...", "type": "..."}}
  ],
  "relationships": [
    {{"source": "...", "target": "...", "type": "..."}}
  ]
}}

Allowed node types: Company, Product, Service, Region
Allowed relations: OPERATES, OFFERS, LAUNCHED, ACQUIRED

Text:
{text}
"""
    response = llm.invoke(prompt)
    try:
        return json.loads(response.content)
    except:
        return {"nodes": [], "relationships": []}


# UI
st.title("GraphRAG – Simple MVP")

chunk1 = st.text_area("Chunk 1")
chunk2 = st.text_area("Chunk 2")
chunk3 = st.text_area("Chunk 3")

if st.button("Reset Database"):
    graph.query("MATCH (n) DETACH DELETE n")
    st.success("Database cleared.")


# Graph
if st.button("Build Graph"):

    chunks = {
        "chunk_1": chunk1,
        "chunk_2": chunk2,
        "chunk_3": chunk3
    }

    for chunk_id, text in chunks.items():

        if not text.strip():
            continue

        extracted = extract_json(text)

        # create source node
        graph.query("""
        MERGE (s:Source {id:$id})
        SET s.name=$id
        """, {"id": chunk_id})

        node_map = {}

        # nodes

        for node in extracted["nodes"]:

            if node["type"] not in NODE_TYPES:
                continue

            node_id = create_id(node["type"], node["id"])
            node_map[node["id"]] = node_id

            graph.query(f"""
            MERGE (n:{node['type']} {{id:$id}})
            SET n.name=$name
            """, {"id": node_id, "name": node["id"]})

            graph.query("""
            MATCH (n {id:$nid})
            MATCH (s:Source {id:$sid})
            MERGE (n)-[:DESCRIBED_IN]->(s)
            """, {"nid": node_id, "sid": chunk_id})

        # relation

        for rel in extracted["relationships"]:

            if rel["type"] not in REL_TYPES:
                continue

            if rel["source"] not in node_map or rel["target"] not in node_map:
                continue

            graph.query(f"""
            MATCH (a {{id:$sid}})
            MATCH (b {{id:$tid}})
            MERGE (a)-[:{rel['type']}]->(b)
            """, {
                "sid": node_map[rel["source"]],
                "tid": node_map[rel["target"]]
            })

    st.success("Graph built.")

    # mermaid export
    nodes = graph.query("""
        MATCH (n)
        RETURN DISTINCT n.id AS id,
               labels(n)[0] AS type,
               n.name AS name
    """)

    edges = graph.query("""
        MATCH (a)-[r]->(b)
        RETURN DISTINCT a.id AS source,
               type(r) AS relation,
               b.id AS target
    """)

    mermaid = ["graph TD"]

    for n in nodes:
        mermaid.append(f'{n["id"]}["{n["type"]}: {n["name"]}"]')

    for e in edges:
        mermaid.append(f'{e["source"]} -->|{e["relation"].lower()}| {e["target"]}')

    st.subheader("Mermaid Output")
    st.code("\n".join(mermaid), language="markdown")
