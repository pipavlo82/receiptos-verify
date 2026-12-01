# Recheck the public website bundle

Reviewed website candidate `50eacb033eb2b028c33e1bf3f5f19a990265f7d1` was built with native verifier `f39ac3b289be6baef1140c53976d525d8eb45c8c`. Its static manifest contains 41 routes, including aliases and the two Guardian History archives. Use the following separately recorded pins when checking this candidate.

| Object | SHA-256 |
| --- | --- |
| Public asset manifest | `664352c5a86fa4cf1bbf0a5b654e71eb76217d29869171d362333ba20e32c7b3` |
| Standard-library Python checker | `d2909b9251e823184344971951f49dcf1fa4a98b4f293f1c164535a9831a623e` |

These commands apply once a deployment serves the new manifest endpoint. Use a fresh directory and Python 3. On a shell with curl and sha256sum:

```sh
curl -fsS https://re4ctor.com/verify-public-assets.py -o verify-public-assets.py &&
printf '%s  %s\n' d2909b9251e823184344971951f49dcf1fa4a98b4f293f1c164535a9831a623e verify-public-assets.py | sha256sum -c - &&
python3 -I verify-public-assets.py https://re4ctor.com 664352c5a86fa4cf1bbf0a5b654e71eb76217d29869171d362333ba20e32c7b3
```

The checker compares the exact manifest bytes and then downloads and hashes each listed response. It also prints the website commit reported by the builder. A later build can have a different commit and identical static bytes. A different manifest needs its own reviewed pin. A match establishes the identity of the listed public bytes. Native execution, the dynamic API responses and execution authorization require separate evidence.
