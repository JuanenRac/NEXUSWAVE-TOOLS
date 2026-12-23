# Security

* `check` and `report` only read files. `server` only reads from the server and follows no redirect, so the read token stays with the address given.
* `server` accepts an `http://` address: the read token then travels in clear. Use `https://` over a network.
* `sign` passes on the path of the private key and never opens or prints the key; the key is kept outside every repository.
* Nothing is published by any command: `sign` prints the line that publishes.
