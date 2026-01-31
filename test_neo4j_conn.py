from neo4j import GraphDatabase

URI = "neo4j://127.0.0.1:7687"
USER = "neo4j"
PASSWORD = "GKC20030611"

print("准备连接 Neo4j:", URI, USER)

try:
    driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))
    print("Driver 创建成功")

    with driver.session() as session:
        print("Session 创建成功，准备执行 Cypher...")
        result = session.run("RETURN 1 AS n")
        record = result.single()
        print("查询结果:", record)

    driver.close()
    print("连接测试完成")
except Exception as e:
    print("发生异常：", repr(e))