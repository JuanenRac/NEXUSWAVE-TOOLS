<!-- =============================================================================
NEXUSWAVE-TOOLS
Copyright (C) JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
GPL-3.0-or-later - see LICENSE
============================================================================= -->

<p align="center">
  <img src="images/NEXUSWAVE_BANNER.svg" alt="NEXUSWAVE-TOOLS banner" width="100%">
</p>

# NEXUSWAVE-TOOLS

<p align="center">
  <a href="README.md">English</a> |
  <a href="README_spa.md">Español</a> |
  <a href="README_deu.md">Deutsch</a> |
  <a href="README_fra.md">Français</a> |
  <a href="README_ita.md">Italiano</a> |
  <a href="README_jpn.md">日本語</a> |
  <a href="README_zho.md">简体中文</a> |
  <b>Português</b>
</p>

### Utilitários de teste, diagnóstico e manutenção

<p align="center">
  <img src="https://img.shields.io/badge/License-GPL--3.0--or--later-0284c7.svg" alt="License">
  <img src="https://img.shields.io/badge/Version-0.0.3-1d4ed8.svg" alt="Version">
  <img src="https://img.shields.io/badge/Maturity-scaffolding-94a3b8.svg" alt="Maturity">
</p>

---

**Ponto da situação:** versão 0.0.3. Por agora, existem as primeiras peças da cadeia de áudio, experimentadas apenas com testes automáticos e em simulação; as restantes funções descritas abaixo estão previstas. Nada foi experimentado em hardware real.

| | |
|---|---|
| Testes | 127 (`unittest`) |

## Resumo

O NEXUSWAVE é uma plataforma modular de nós, subsistemas e ferramentas para gerar, processar, distribuir, supervisionar e controlar a radiodifusão FM analógica. Trabalha com MPX em banda base; não gera nem amplifica RF.

Utilitários de linha de comandos para testar, diagnosticar, configurar e manter, e ajudas comuns de publicação. Hoje indicam o manifesto e a versão de cada repositório. Tem ainda um comando de verificação da coerência dos manifestos de projeto dos repositórios de uma pasta (chaves obrigatórias, níveis de evidência e de maturidade, indicador de hardware booleano, versão igual à do ficheiro de empacotamento), com as regras lidas de um ficheiro de configuração. Tem ainda um comando sign para as releases do servidor, do Studio e do ecrã local, e um comando server que lê o estado de saúde, a versão e os nós de um NEXUSWAVE-SERVER em execução. Os seus comandos aes67 enviam e recebem áudio por RTP na forma do AES67 (L16 e L24, SDP, SAP, dois caminhos, RTCP, um relógio PTPv2 por software e correção de desvio); cada função tem o seu interruptor e tudo o que usa a rede vem desligado. Experimentado apenas em loopback, não com equipamento AES67; ver docs/AES67.md.

## Capturas de ecrã

<p align="center">
  <img src="docs/screenshots/tools-report.png" alt="Saída real do relatório e da verificação sobre os repositórios da família." width="100%">
</p>

<p align="center"><em>Saída real do relatório e da verificação sobre os repositórios da família.</em></p>

## Estado do projeto

🟢 Feito e verificado · 🟡 Funciona, com limites conhecidos · 🟠 Feito em parte ou por verificar · 🔴 Por fazer

| Área | Estado | O que significa aqui |
|---|---|---|
| Software | 🟠 | Escrito em parte: o estado da cadeia de áudio está feito e experimentado em simulação; as restantes funções previstas não estão escritas. |
| Testes | 🟠 | Testes automáticos com dados sintéticos e dobles; sem equipamento real, sem broker real e sem navegador. |
| Hardware | 🔴 | Nada correu em hardware real. |
| Documentação | 🟠 | Oito README e primeiras notas; crescerá com o código. |

## Âmbito previsto

- Relatório das versões de todos os repositórios
- Verificação da configuração antes de a gravar num nó
- Ajudas para publicar versões

## Arquitetura

<p align="center">
  <img src="images/architecture.svg" alt="NEXUSWAVE-TOOLS - Arquitetura" width="100%">
</p>

Partes principais: Manifest report, Configuration check, Command line.

## Estrutura do repositório

<p align="center">
  <img src="images/repository-structure.svg" alt="NEXUSWAVE-TOOLS - Estrutura do repositório" width="100%">
</p>

## Primeiros passos

Clone o repositório e execute a verificação e os testes (Python 3.11 ou superior; as restantes ferramentas dependem da linguagem do repositório):

```bash
git clone https://github.com/JuanenRac/NEXUSWAVE-TOOLS.git
cd NEXUSWAVE-TOOLS
python tools/nexuswave_ci_validate.py
python tools/nexuswave_project_tool.py build-test .
```

## Regras básicas

- Nada aqui está validado em hardware real; os resultados vêm de documentos, testes ou simuladores.
- As proteções críticas são físicas ou de um controlador independente; nenhuma função ou comando as anula e cada nó mantém autonomia local.
- Na bancada, use carga fictícia ou nenhum andar de RF e cumpra a lei do seu país.

## Repositórios relacionados

**NEXUSWAVE** é composto por repositórios independentes. Cada um tem a sua versão, os seus testes e o seu README; esta é a família completa:

* **[NEXUSWAVE-DOCS](https://github.com/JuanenRac/NEXUSWAVE-DOCS)** - Documentação, marca e gerador de README do NEXUSWAVE
* **[NEXUSWAVE-CORE](https://github.com/JuanenRac/NEXUSWAVE-CORE)** - Contratos, modelos e esquemas partilhados do NEXUSWAVE
* **[NEXUSWAVE-API](https://github.com/JuanenRac/NEXUSWAVE-API)** - Contrato HTTP, WebSocket e MQTT com versão do NEXUSWAVE
* **[NEXUSWAVE-SDK](https://github.com/JuanenRac/NEXUSWAVE-SDK)** - Bibliotecas cliente da API do NEXUSWAVE
* **[NEXUSWAVE-TEST](https://github.com/JuanenRac/NEXUSWAVE-TEST)** - Simuladores, vetores de conformidade e bancadas do NEXUSWAVE
* **[NEXUSWAVE-AUDIO-DSP](https://github.com/JuanenRac/NEXUSWAVE-AUDIO-DSP)** - Algoritmos DSP reutilizáveis e motores MPX e RDS
* **[NEXUSWAVE-FIRMWARE](https://github.com/JuanenRac/NEXUSWAVE-FIRMWARE)** - Software embebido comum dos nós NEXUSWAVE
* **[NEXUSWAVE-NODE-IP-MPX](https://github.com/JuanenRac/NEXUSWAVE-NODE-IP-MPX)** - Áudio IP para MPX estéreo e RDS
* **[NEXUSWAVE-NODE-RDS](https://github.com/JuanenRac/NEXUSWAVE-NODE-RDS)** - Nó de geração RDS
* **[NEXUSWAVE-NODE-AUDIO-PROCESSOR](https://github.com/JuanenRac/NEXUSWAVE-NODE-AUDIO-PROCESSOR)** - Nó de processamento de áudio e redundância de fontes
* **[NEXUSWAVE-NODE-MONITOR](https://github.com/JuanenRac/NEXUSWAVE-NODE-MONITOR)** - Monitor e analisador de áudio, MPX e RDS
* **[NEXUSWAVE-NODE-TRANSMITTER-CONTROL](https://github.com/JuanenRac/NEXUSWAVE-NODE-TRANSMITTER-CONTROL)** - Telemetria, alarmes e controlo autorizado de transmissores
* **[NEXUSWAVE-SERVER](https://github.com/JuanenRac/NEXUSWAVE-SERVER)** - Servidor de API do NEXUSWAVE
* **[NEXUSWAVE-NETWORK](https://github.com/JuanenRac/NEXUSWAVE-NETWORK)** - Transporte, descoberta e comunicação segura
* **[NEXUSWAVE-MONITORING](https://github.com/JuanenRac/NEXUSWAVE-MONITORING)** - Serviço de telemetria e alarmes do servidor
* **[NEXUSWAVE-UI](https://github.com/JuanenRac/NEXUSWAVE-UI)** - Componentes web partilhados e regras de design
* **[NEXUSWAVE-STUDIO](https://github.com/JuanenRac/NEXUSWAVE-STUDIO)** - Consola web do NEXUSWAVE
* **[NEXUSWAVE-HMI-LOCAL](https://github.com/JuanenRac/NEXUSWAVE-HMI-LOCAL)** - Ecrã tátil local de operação
* **[NEXUSWAVE-HARDWARE](https://github.com/JuanenRac/NEXUSWAVE-HARDWARE)** - Eletrónica, mecânica e cadeia MPX analógica
* **NEXUSWAVE-TOOLS** (este repositório) - Utilitários de teste, diagnóstico e manutenção
* **[NEXUSWAVE-UPDATER](https://github.com/JuanenRac/NEXUSWAVE-UPDATER)** - Instala e atualiza o NEXUSWAVE num computador
* **[NEXUSWAVE-ANDROID](https://github.com/JuanenRac/NEXUSWAVE-ANDROID)** - Operação remota e supervisão em Android
* **[NEXUSWAVE-IOS](https://github.com/JuanenRac/NEXUSWAVE-IOS)** - Operação e supervisão remotas no iPhone
* **[NEXUSWAVE-WATCH-ANDROID](https://github.com/JuanenRac/NEXUSWAVE-WATCH-ANDROID)** - Estado e alarmes num relógio Wear OS

## 👤 Autor

**JuanenRac (Electro Hobby 3D)** · electrohobby3d@gmail.com

## Licença

GPL-3.0-or-later. Ver [LICENSE](LICENSE). Verifique as licenças do código de terceiros antes de o reutilizar.
