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


# a multi-source sideload of both suppliers of a product
BOTH = {"main": "supplier", "backup": "backup_supplier"}


def name_serializer(model, *fields):
    """A ModelSerializer of the model rendering its name, and the given fields."""
    from rest_framework import serializers

    meta = type("Meta", (), {"model": model, "fields": ["name", *fields]})
    return type(f"{model.__name__}NameSerializer", (serializers.ModelSerializer,), {"Meta": meta})
