# AutodeskFusionMCP — Construção Civil

Kit de receitas Python para aplicar materiais de construção (coberturas) em modelos
do Autodesk Fusion, conduzido por um agente (Claude) através de MCP.

Dada uma **face de água selecionada** no Fusion, gera e corta automaticamente:

- **Lambrim** (pranchas com juntas desencontradas)
- **OSB** (placas verticais com desencontro horizontal)
- **Lã de Rocha** (placas entre vigas ou em grelha contínua)
- **Tela Vapor** (faixas de rolo)
- **SubTelha ondulada** (chapas com sobreposição)
- **Ripado PVC** (ripas com passo configurável)
- **Telha Lusa** (com inclinação de assentamento e alinhamento a muros corta-fogo)
- **Vigas** (linhas com passo configurável)

Tudo é recortado pelo contorno exato da face (prisma de corte), incluindo zonas em L
e bordos diagonais, e opcionalmente por muros (meios-espaços). Inclui `inventario()`
para contagem de peças inteiras/cortadas e equivalentes de compra.

## ⚠️ Isto NÃO funciona sozinho — requer o bridge

Este kit corre **dentro do Fusion**, através do add-in + servidor MCP do projeto
[ndoo/fusion360-mcp-bridge](https://github.com/ndoo/fusion360-mcp-bridge).
Tens de integrar este ficheiro no teu clone desse repositório:

```bash
# 1. clona e instala o bridge original (segue o README dele)
git clone https://github.com/ndoo/fusion360-mcp-bridge.git
cd fusion360-mcp-bridge

# 2. traz o kit para dentro do clone
curl -o scripts/cobertura_kit.py \
  https://raw.githubusercontent.com/guibot/AutodeskFusionMCP-ConstrucaoCivil/main/cobertura_kit.py
```

O agente (Claude Code apontado à pasta do clone) lê o ficheiro e injeta-o nos scripts
que envia ao Fusion via `fusion_execute`. Não há nada para "instalar" no Fusion além
do add-in do bridge.

## Uso

No Fusion: seleciona a face da água. Depois (via `fusion_execute`, com o conteúdo
de `cobertura_kit.py` injetado no topo do script):

```python
frame = AguaFrame.from_face(ui.activeSelections.item(0).entity)
# opcional: encostar a um muro vertical
# frame.muro(ponto_xy=(988.6, 49.1), direcao_xy=(0.109, 0.994), lado_normal_xy=(-0.994, 0.109))

grupo = novo_grupo("Zona X")   # cai no componente ativo (radio button)
add_bodies(grupo, "La de Rocha Zona X", la_de_rocha(frame))
add_bodies(grupo, "Tela Vapor Zona X",  tela_vapor(frame, offset=12.0))
add_bodies(grupo, "SubTelha Zona X",    subtelha(frame, offset=12.1))
add_bodies(grupo, "Ripado PVC Zona X",  ripado(frame, offset=17.5))
add_bodies(grupo, "Telhas Zona X",      telhas(frame, telha_master(), offset=19.5))

inventario()   # tabela de contagens para orçamento
```

Os `offset` são as alturas acumuladas da pilha em cm (lã 12 → tela 0,1 → subtelha 5,4
→ ripado 2 → telha). Dimensões de todas as peças são parametrizáveis nos argumentos.

A telha mestre é construída dos parâmetros (`telha_lusa_master`) — sem dependências
de documentos externos; se existir um corpo "Telha Lusa" num documento aberto, é usado.

## Recomendações para o documento Fusion

- **Modo direto** (sem histórico de desenho): centenas de corpos + timeline paramétrica
  = recomputes de minutos e marcador a saltar. Desliga o histórico.
- **Design Intent Hybrid** (não Assembly): senão o separador SOLID desaparece.
- Unidades da API em **cm**.
- Timeout na resposta do bridge ≠ falha: verifica o estado antes de repetir.

## Origem

Destilado de um projeto real de reabilitação de cobertura (2026), onde cada receita
foi afinada contra os erros clássicos: sobreposição da subtelha, inclinação de
assentamento da telha, alinhamento de canudos a muros diagonais, referenciais de
águas com pendentes opostas.

## Licença

MIT — ver [LICENSE](LICENSE).
