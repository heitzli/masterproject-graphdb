from time import sleep, time_ns

from neo4j import GraphDatabase

uri = "neo4j://localhost:7687"
driver = GraphDatabase.driver(uri)
with driver.session() as session:
    start = time_ns()
    result = session.run("""
    MATCH (p:PERSON {firstname:"Judy", lastname:"Williams"})-[k:KNOWS]->(f)
    WHERE k.context = "work"
    RETURN DISTINCT f
     """)

    records = list(result)  # materialize all data

    print(f"Total time: {(time_ns() - start) / 1_000_000:.2f}ms")

    summary = result.consume()
    print(f"Result available after: {summary.result_available_after}ms")
    print(f"Result consumed after: {summary.result_consumed_after}ms")
    nodes = []
    relationships = set()
    # for record in records:
    #    m = record["n"]
    #    nodes.append(m.get("name"))
    print(f"Number of records fetched: {len(records)}")
    print(f"Unique nodes returned: {len(nodes)}")
    print(f"Unique relationships returned: {len(relationships)}")
    print(nodes)
