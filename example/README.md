# Example project

A small Django REST framework project using drf-sideloading, with the models of the library's README. It runs against
the working copy of the library in the parent directory, with [uv](https://docs.astral.sh/uv/).

Set it up, with example data, and run it:

```shell
sh scripts/devsetup.sh
sh scripts/dev.sh
```

Then try, in a browser or with curl:

- http://127.0.0.1:8000/products/?sideload=categories,suppliers,partners
- http://127.0.0.1:8000/products/?sideload=suppliers[secondary]: one source of a multi-source sideload
- http://127.0.0.1:8000/products/?sideload=partners&partner_name=2: partners narrowed per request
- http://127.0.0.1:8000/products/1/?sideload=suppliers: a detail view
- http://127.0.0.1:8000/categories/?sideload=products,suppliers,partners: nested lookups
- http://127.0.0.1:8000/products/?sideload=nope: an unknown sideload, refused

Partner 4 is inactive: a filter backend leaves it out for everyone but staff users.
