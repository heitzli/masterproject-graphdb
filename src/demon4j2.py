from time import sleep, time_ns

from neo4j import GraphDatabase

uri = "neo4j://localhost:7687"
driver = GraphDatabase.driver(uri)
with driver.session(database="neo4j") as session:
    start = time_ns()

    records = session.run("""
        MATCH (m), (n)
    WHERE COUNT { (m)-->() } = 125 AND COUNT { (n)-->() } = 126
    WITH m, n
    RETURN shortestPath((m)-[*]->(n)) AS p, length(shortestPath((m)-[*]->(n))) AS res
   LIMIT 1
        
     """)

    # records = result.value()  # materialize all data

    print(f"Total time: {(time_ns() - start) / 1_000_000:.2f}ms")

    #
    nodes = []
    relationships = set()
    for record in records:
        path = record["p"]
        for i, node in enumerate(path.nodes):
            print(f"  Node {i}: {dict(node).get('firstName')}")
            if i < len(path.relationships):
                rel = path.relationships[i]
                print(f"  -{rel.type}->")
        print(record["res"])
    summary = records.consume()
    print(f"Result available after: {summary.result_available_after}ms")
    print(f"Result consumed after: {summary.result_consumed_after}ms")
    # print(f"Number of records fetched: {len(records)}")
    print(f"Unique nodes returned: {len(nodes)}")
    print(f"Unique relationships returned: {len(relationships)}")
