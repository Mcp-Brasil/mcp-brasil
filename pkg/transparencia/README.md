# Motor de transparência municipal (Go) — fatia 1

Primeira fatia da quebra do PR #59, conforme review do mantenedor:
fundação do motor com a guarda anti-SSRF e o primeiro conector
federal (SICONFI), sem parâmetro `url` livre exposto.

- `ssrf.go` — `IsPublicIP`, `ValidatePublicURL` e transporte HTTP
  guardado (dial só para IP público validado, redirects validados,
  anti DNS-rebinding). Toda requisição do motor sai por aqui.
- `model.go` — tipos de resultado compartilhados.
- `fetcher.go` — probe de conectividade de portais.
- `siconfi.go` — DCA/RREO/RGF/entregas do Tesouro Nacional. Base fixa,
  parâmetros validados e paginação da API seguida (`hasMore`/`offset`).
- `normalize.go` — normalização de texto/valores.

Próximas fatias (PRs separados): descoberta de portal + hub de
consulta; conectores por plataforma em grupos pequenos; camada
Python (tools) com validação de URL na borda. Megasoft (#52) e
NucleoGov (#53) seguem em Python — o motor não duplica essas
features; onde houver sobreposição, a feature Python existente
tem precedência na exposição MCP.
