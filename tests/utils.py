def names(objects):
    """The names of serialized objects, as a set."""
    return {obj["name"] for obj in objects}


def tables(queries):
    """The table each captured query selects from, outside its subqueries."""
    found = []
    for query in queries:
        sql, depth = query["sql"], 0
        for position, char in enumerate(sql):
            depth += {"(": 1, ")": -1}.get(char, 0)
            if depth == 0 and sql.startswith(' FROM "', position):
                found.append(sql[position + 7 : sql.index('"', position + 7)])
                break
    return found
