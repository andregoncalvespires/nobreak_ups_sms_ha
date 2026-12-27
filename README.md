# Nobreak UPS (SMS, TS Shara e Megatec) — integração customizada para Home Assistant

[![Validate HACS](https://github.com/andregoncalvespires/nobreak_ups_sms_ha/actions/workflows/validate.yml/badge.svg)](https://github.com/andregoncalvespires/nobreak_ups_sms_ha/actions/workflows/validate.yml)
[![Hassfest](https://github.com/andregoncalvespires/nobreak_ups_sms_ha/actions/workflows/hassfest.yml/badge.svg)](https://github.com/andregoncalvespires/nobreak_ups_sms_ha/actions/workflows/hassfest.yml)

Integração nativa do Home Assistant para monitorar e testar nobreaks ligados
por USB/serial, com detecção automática das portas disponíveis. Na configuração
você escolhe a **marca e o modelo** do seu nobreak e a integração aplica o
protocolo e os valores padrão corretos.

## Modelos suportados

| Marca | Modelo | Protocolo | Situação |
|---|---|---|---|
| SMS | PRO 700VA | binário SMS | testado |
| TS Shara | XPro Senoidal 1800VA | Megatec Q1 (texto) | testado |
| Outro | Genérico (protocolo Megatec Q1) | Megatec Q1 (texto) | não testado: serve de ponto de partida para outros nobreaks com conexão USB/serial |

Para outro modelo, comece pelo "Genérico (protocolo Megatec Q1)": confira
capacidade (VA), fator de potência e a tensão da bateria na etiqueta. Se o seu
nobreak funcionar, abra uma issue informando marca e modelo para ele entrar na
lista.

## Por que isso existe

O nobreak SMS PRO não fala o protocolo padrão de UPS Tools do HA — ele
usa uma variante binária do protocolo Megatec/Voltronic. O fluxo Node-RED
original enviava comandos hexadecimais fixos (`51 ff ff ff ff b3 0d` etc.) e
fazia o parse manual da resposta por posição de byte. Esta integração faz o
mesmo trabalho, mas:

- expõe a seleção da porta serial numa tela de configuração, com
  auto-detecção via `serial.tools.list_ports`;
- deixa capacidade (VA), fator de potência e intervalo de leitura
  configuráveis pela interface, sem precisar editar código;
- calcula o checksum genericamente (two's complement da soma dos bytes),
  em vez de comandos hardcoded — então adaptar para outro nobreak da mesma
  família de protocolo deve ser simples.

## Instalação

**Opção A — HACS (repositório customizado)**
1. HACS → Integrações → menu (⋮) → "Repositórios customizados".
2. URL: `https://github.com/andregoncalvespires/nobreak_ups_sms_ha`, categoria
   "Integration".
3. Instale "Nobreak SMS (Serial UPS)" e reinicie o Home Assistant.

Ou use o link direto (My Home Assistant):
`https://my.home-assistant.io/redirect/hacs_repository/?owner=andregoncalvespires&repository=nobreak_ups_sms_ha&category=integration`

**Opção B — manual**
1. Copie a pasta `custom_components/sms_nobreak` para
   `<config>/custom_components/sms_nobreak` na sua instalação.
2. Reinicie o Home Assistant.

## Configuração

1. Ajustes → Dispositivos e serviços → Adicionar integração → "Nobreak UPS".
2. Escolha a marca e o modelo do seu nobreak.
3. A tela seguinte lista as portas seriais detectadas no momento (preferindo o
   caminho estável em `/dev/serial/by-id/...`, para sobreviver a
   reboots/trocas de porta USB). Se o nobreak não aparecer na lista, escolha
   "Digitar caminho manualmente…".
4. Baud rate, capacidade nominal (VA) e fator de potência já vêm preenchidos
   para o modelo escolhido e podem ser ajustados. Nos modelos que não informam
   a carga da bateria em %, ela é estimada pela tensão da bateria; os valores
   padrão são para banco de 24 V. Se o seu banco tiver outra tensão, ajuste a
   tensão com a bateria vazia e cheia (o sensor "Tensão da bateria" ajuda a
   conferir).
5. A integração abre a porta e confere se uma resposta de status válida
   volta antes de criar a entrada; se não vier nada compatível, ela avisa em
   vez de criar entidades quebradas.
6. Capacidade, fator de potência, intervalo de leitura e a tensão da bateria
   podem ser reajustados depois em "Configurar" na própria integração.

Instalações feitas antes da escolha de modelo continuam funcionando como
SMS PRO 700VA, sem precisar reconfigurar.

## Entidades criadas

**Sensores:** última tensão de entrada, tensão de entrada, tensão de saída,
potência de saída (%), potência de saída (W, calculada), frequência de
saída, nível de bateria, temperatura e, nos modelos que informam, tensão da
bateria.

**Binários:** operando na bateria, bateria fraca, bypass, boost (ou "bypass/boost
ativo", nos modelos que reportam um único indicador), problema no
nobreak (inverso do flag "UPS OK"), teste em andamento, desligamento
agendado, alarme sonoro ativo.

**Botões:** iniciar teste de bateria (10s / 5min), testar até descarregar,
parar teste.


## Diagnóstico

- **Baixar diagnósticos:** em Configurações → Dispositivos e serviços → esta
  integração → ⋮ → "Baixar diagnósticos". O arquivo traz o modelo, a
  configuração, a última resposta crua do nobreak e, nos nobreaks Megatec, as
  respostas aos comandos `F` (valores nominais) e `I` (fabricante, modelo e
  firmware). Anexe-o ao reportar um problema.
- **Log de debug:** para ver cada byte enviado e recebido, adicione ao
  `configuration.yaml` e reinicie o Home Assistant:

  ```yaml
  logger:
    logs:
      custom_components.sms_nobreak: debug
  ```

- **Temperatura:** o valor vem do 7º campo da resposta `Q1`, o mesmo que o NUT
  lê. Alguns aparelhos enviam sempre `25.0` nesse campo (sem sensor real); se for
  o seu caso, você pode desabilitar a entidade em Configurações → Entidades.

## Versões

As tags e releases do GitHub são criadas automaticamente pelo workflow
`.github/workflows/release.yml`. A versão da integração é o campo `version`
de `custom_components/sms_nobreak/manifest.json`.

Para publicar uma nova versão:

1. Suba o campo `version` no `manifest.json` (por exemplo, de `0.1.1` para `0.1.2`).
2. Faça o commit e o push (ou o merge de um PR) na branch `main`.
3. O workflow lê a versão, e, se a release `v<versão>` ainda não existir, cria a
   tag e a release apontando para esse commit, com notas geradas a partir dos
   commits e PRs desde a release anterior.

Versões com sufixo, como `0.2.0-dev` ou `0.2.0-rc1`, são publicadas como
**pre-release**. O HACS só as oferece a quem ativar "Mostrar versões beta" nas
opções do repositório; as demais pessoas continuam recebendo apenas a última
versão estável.

O workflow só roda quando o `manifest.json` muda na `main`, e é idempotente: se a
release já existir, nada é feito. Também pode ser executado manualmente em
Actions → Release → "Run workflow". O HACS usa a tag da release mais recente
para oferecer a atualização aos usuários.
