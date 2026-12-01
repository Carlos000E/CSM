# C-Simple (`.csm`)

Linguagem científica com sintaxe familiar de C, sem a burocracia:
sem `;`, sem headers, sem ponteiros, sem declarar tipos.
Roda em **Windows, macOS e Linux**, direto do terminal.
Um único arquivo (`csm.py`), **zero dependências** (só Python 3.8+).

## Instalar e usar

```bash
python csm.py                  # REPL interativo
python csm.py exemplos/ciencia.csm
python csm.py -e 'print(mean([1,2,3,4]))'

pip install .                  # opcional: cria o comando `csm`
csm exemplos/automacao.csm
```

## Instalar no celular (Termux e terminal Linux do Samsung)

Você só precisa mandar **um arquivo** para o celular: `csm-install.sh`
(ele já carrega o interpretador dentro dele).

**Termux (Android)**
```bash
pkg install python
termux-setup-storage                       # só na primeira vez
sh ~/storage/downloads/csm-install.sh
csm --info
```

**Terminal Linux do Android / Samsung (Debian/Ubuntu)**
```bash
sudo apt install python3
sh csm-install.sh
# se pedir, adicione ao PATH:
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && . ~/.bashrc
csm --info
```

Para remover: `sh csm-install.sh --remover`.
Gráficos e histogramas se ajustam sozinhos à largura da tela do celular.

## Gerar o executável portátil

```bash
python build.py        # cria dist/csm.pyz, dist/csm-install.sh e dist/c-simple-mobile.zip
```

- `csm.pyz`: executável único. Roda com `python3 csm.pyz arquivo.csm` em qualquer sistema com Python 3.8+
  (no Linux/macOS também com `chmod +x csm.pyz && ./csm.pyz`).
- `csm-install.sh`: instalador de arquivo único para Termux, Linux e macOS.
- `csm.bat`: launcher para Windows (deixe ao lado do `csm.pyz`).

## Atualizar

```bash
csm update --url https://SEU-SITE/latest.json   # só na 1ª vez: guarda o endereço
csm update                                      # busca e instala a versão nova
csm update --verificar                          # só avisa se há versão nova
csm update --voltar                             # volta para a versão anterior
sh csm-install.sh --atualizar                   # mesmo que "csm update"
```

O `csm update` baixa o `latest.json`, compara versões, confere o **sha256**, testa o
arquivo novo e só então troca o instalado (guardando um `.bak`). Se algo falhar, nada muda.

**Publicando uma versão nova** (você precisa hospedar 2 arquivos na mesma pasta, ex. GitHub):

1. Aumente `VERSION` em `csm.py` e rode `python build.py --url https://SEU-SITE/latest.json`
2. Suba `dist/csm.pyz` e `dist/latest.json` para o seu site/repositório
3. Quem já tem a C-Simple recebe com `csm update`

Exemplos de endereço no GitHub:
`https://raw.githubusercontent.com/USUARIO/REPO/main/dist/latest.json` ou
`https://github.com/USUARIO/REPO/releases/latest/download/latest.json`.

## Escrever programas de várias linhas (sem editor)

No `csm` interativo, cada Enter roda a linha. Para escrever um programa inteiro:

```
csm> :prog          começa o modo programa (nada roda ainda)
  1| ...            digite quantas linhas quiser
csm> :rodar         executa tudo
csm> :salvar meu    grava em meu.csm  (depois: csm meu.csm)
```

Outros comandos: `:ver`, `:apagar` (última linha), `:fim`, `:cancelar`, `:ajuda`.

## A linguagem em 1 minuto

```
use stats, io                       // opcional: documenta os módulos usados

x = 3.5                             // int, float, str, bool
v = [1, 2, 3]                       // vec: contas elemento a elemento
v * 2 + 1                           // [3, 5, 7]
m = [[2, 1], [1, 3]]                // mat
m @ v                               // produto matricial
0..10                               // intervalo 0..9

fn area(r: float) -> float {        // tipos opcionais (documentação)
    return pi * r ^ 2
}
dobro = x => x * 2                  // lambda

if x > 3 { print("grande") } else { print("pequeno") }
for i in 1..4 { print(i) }

dados = read_csv("medidas.csv")     // table
dados |> where(valor > 0) |> describe   // pipe; colunas viram variáveis
dados["temp"] |> map(c => c + 273.15) |> mean
plot(dados["temp"], title: "Temperatura")   // gráfico ASCII no terminal
```

Operadores: `+ - * / % ^ @`, `== != < > <= >=`, `and or not`, `|>`, `..`.
Comentários: `//` ou `#`. Erros mostram arquivo, linha e o trecho do código.

## Biblioteca embutida

| Área | Funções |
|---|---|
| Estatística | `mean std var median percentile min max sum corr linreg cumsum sort rand randn seed` |
| Matemática | `sqrt sin cos tan exp log log10 abs round floor ceil pi e` |
| Álgebra / numérica | `linspace zeros ones eye transpose dot norm solve integrate` |
| Tabelas | `read_csv save head describe select sort_by columns where` |
| Gráficos | `plot hist` |
| Automação | `files exists read write sh env args ask sleep now exit` |
| Texto | `upper lower trim split join` |

## Roadmap

1. Backend que transpila `.csm` → C para desempenho nativo
2. Módulos extras: `ode`, `fft`, `optimize`, exportação de gráficos (SVG/PNG)
3. Pacotes (`use meu_modulo`) e testes embutidos (`test "nome" { ... }`)
4. Binário nativo (ARM/x86) gerado pelo backend C, sem precisar de Python
