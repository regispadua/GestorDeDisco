# Gestor de Disco v6.0

Suite completa de gestão de armazenamento para **Windows 11**: dashboard em tempo real, diagnóstico SMART/NVMe, partições, benchmark, clonagem, backup verificado, Time Machine por cópias de sombra (VSS), busca instantânea na MFT, monitor de I/O, fotos semelhantes, Disk Passport em PDF e gestão completa de mídias removíveis.

> **Software livre, sem assinatura digital.** O executável não é assinado (decisão do autor). O SmartScreen pode exibir um aviso na primeira execução; use **Mais informações → Executar assim mesmo** se confiar na origem. Todo o código-fonte está neste repositório.

---

## Novidades da v6.0

- **Dashboard inicial** com saúde geral, espaço livre, temperatura máxima, mídias removíveis, último backup, alertas e previsão de espaço com gráfico de tendência.
- **Sidebar de navegação** por grupos + **paleta de comandos `Ctrl+K`**.
- **Time Machine (VSS)**: cria, lista, monta, desmonta e exclui snapshots; restaura arquivos de versões anteriores; cria pontos de restauração.
- **Busca instantânea**: lê a MFT do NTFS (com Admin) ou indexa por varredura em SQLite; aceita linguagem natural como `videos acima de 1 GB sem abrir há 2 anos`.
- **Monitor ao vivo**: leitura/escrita, IOPS, latência, ocupação, top processos e diagnóstico automático de lentidão.
- **Backup verificado**: incremental em partes ZIP, SHA-256 por arquivo, restauração granular e **criptografia AES-GCM** opcional.
- **Disk Passport**: relatório PDF/HTML com inventário, SMART, partições, risco e recomendações.
- **Fotos semelhantes**: hash perceptual (dHash + BK-tree) para achar cópias redimensionadas, prints e sequências.
- **Apagamento seguro** de mídias removíveis: `clean all` (zeros) ou **SANITIZE** via smartctl.
- **Bandeja do sistema** (pystray) com notificações e menu rápido.
- **CLI `gdd`** para automação: `scan`, `health`, `search`, `report`, `backup`, `media`, `monitor`, `diagnose`, `photos`, `update`.
- **Atualizações** consultadas na API de Releases do GitHub, com verificação SHA-256 quando a release informa o hash.

---

## Principais Funcionalidades

### 1. Dashboard e Visão Geral
- Cartões de saúde, espaço livre, temperatura, mídias, backup e alertas.
- Tabela de discos físicos com score preditivo e nível de risco.
- Previsão de esgotamento do espaço com base no histórico local.
- Atalhos para análise, snapshot VSS, backup, busca, monitor e fotos.

![Dashboard do Gestor de Disco](docs/screenshots/09_dashboard.png)

---

### 2. Análise de Espaço em Disco (estilo TreeSize)
- Varredura paralela por pastas (`os.scandir` multi-thread) com botão **Parar** e **drill-down** por duplo clique.
- Exibe tamanho, `%` do diretório pai, quantidade de arquivos e data de modificação.
- **3 modos de gráfico:** Top 15 Pastas (barras horizontais), Distribuição por Tipo de Arquivo (rosca) e Ocupação das Partições.
- Exportação em **CSV**, **HTML** e **JSON**, além de **Snapshots (Antes × Depois)** para medir o espaço liberado.

![Aba Espaço em Disco](docs/screenshots/01_espaco.png)

---

### 3. Saúde do Disco (SMART + NVMe + Histórico)
- **SMART portátil embutido:** `smartctl.exe` e `drivedb.h` já empacotados dentro do executável — funciona em qualquer PC com Windows 11 sem instalação externa, com fallback automático para WMI.
- Parsing via **JSON (`smartctl -j -a`)** com suporte completo a **HDD, SSD SATA e SSD NVMe** (Desgaste / *Percentage Used*, Reserva Disponível, TBW, erros de mídia e múltiplos sensores).
- Mapeamento automático **Disco Físico → Partições (`C:`, `D:`, `E:`)**, **Score Preditivo (0–100%)**, medidor visual, alertas configuráveis de temperatura, auto-testes SMART (`short`/`long`) e histórico persistente em SQLite (`%LOCALAPPDATA%\GestorDeDisco`) com gráfico de tendência.

![Aba Saúde SMART](docs/screenshots/02_saude_smart.png)

---

### 4. Partições & Conversões
- Lista todas as partições com tabela (**GPT/MBR**), sistema de arquivos, espaço livre e verificação de **Alinhamento 4K** para SSDs.
- **Validar e Converter MBR → GPT** sem perda de dados (`mbr2gpt.exe`).
- **Converter FAT32 → NTFS** sem formatar (`convert.exe`).
- **Redimensionar Partição** (com consulta aos limites mínimo/máximo suportados), **Formatar Volume** (`NTFS`, `exFAT`, `FAT32`, com trava contra formatar `C:`) e **Renomear Rótulo**.

![Aba Partições e Conversões](docs/screenshots/03_particoes.png)

---

### 5. Duplicatas & Limpeza Inteligente
- **Duplicatas:** busca em passada única com **pré-hash (4 KB iniciais + 4 KB finais)** antes do MD5 completo, mantendo o mais novo e enviando duplicados em lote para a Lixeira.
- **Limpeza:** busca arquivos grandes com filtros por tamanho mínimo (`50 MB` a `1 GB`) e idade (`> 30 dias`, `> 180 dias`, `> 1 ano`), além de limpeza rápida de `%TEMP%`.

---

### 6. Benchmark & Teste de Superfície
- **Benchmark (estilo CrystalDiskMark):** mede escrita sequencial, leitura sequencial e leitura aleatória 4K (IOPS e MB/s), apagando o arquivo temporário automaticamente.
- **Teste de Superfície:** leitura não-destrutiva em blocos do disco físico com mapa visual de latência (verde `< 30 ms`, amarelo `30–150 ms`, laranja `> 150 ms`, vermelho erro).

![Aba Benchmark e Superfície](docs/screenshots/04_benchmark_superficie.png)

---

### 7. Clonagem & Backup em VHDX Montável
- **Backup em `.VHDX` Montável:** cria e atualiza discos virtuais dinâmicos via `diskpart` + `robocopy` (compatível com Windows 11 Home e Pro), com suporte a **Backup Incremental** e botões **Montar / Desmontar VHDX** para abrir no Explorer.
- **Agendamento:** cria tarefa diária no Agendador de Tarefas do Windows (`schtasks`).
- **Clonagem Setor-a-Setor & Imagem `.IMG`:** clona disco físico ou gera imagem bruta com **trava de segurança** que impede sobrescrever o disco de boot/Windows.
- **Cópia Inteligente:** espelhamento apenas dos arquivos existentes (permite migrar para SSD menor se os dados couberem).

![Aba Clonagem e Backup VHDX](docs/screenshots/05_clonagem_vhdx.png)

---

### 8. Criptografia (BitLocker)
- Avalia todos os volumes do Windows 11: status da conversão, `%` criptografado, algoritmo (`XTS-AES 128/256`), proteção, bloqueio e protetores (`TPM`, senha de recuperação).
- Consulta protetores e chave de recuperação sob demanda (sem gravar em disco), permite **Suspender / Retomar Proteção** e **Descriptografar Disco** oficialmente via `manage-bde -off`.

![Aba Criptografia BitLocker](docs/screenshots/06_bitlocker.png)

---

### 9. Segurança & Recuperação (VSS)
- **Limpeza Segura de Espaço Livre (*Secure Wipe*):** sobrescreve apenas blocos livres (1 passada com zeros ou 3 passadas DoD aleatórias) sem tocar nos arquivos existentes.
- **Destruidor de Arquivos (*Shredder*):** sobrescreve e remove permanentemente arquivos sensíveis.
- **Cópias de Sombra (VSS):** lista pontos de versões anteriores disponíveis no Windows.

![Aba Segurança e VSS](docs/screenshots/07_seguranca_vss.png)

---

### 10. Sistemas de Arquivos Linux & macOS
- **Detecção por superbloco**, sem instalar drivers ou WSL: **ext2, ext3, ext4, Btrfs, XFS, F2FS, Linux Swap, LUKS**, **APFS (macOS), HFS+/HFSX**, além de **ISO 9660, UDF, NTFS, exFAT, FAT32 e ReFS**.
- Mostra rótulo, UUID, tamanho, espaço livre, tamanho de bloco, recursos (extents, 64-bit, journal, metadata_csum) e se o volume está **criptografado (LUKS/FileVault)**.
- **Navegador interno para ext2/ext3/ext4:** abre pastas, lista arquivos com tamanho/inode e **extrai arquivos ou árvores inteiras** para o Windows, inclusive a partir de **imagens `.img`/`.iso`**.
- Partições sem letra (típicas de Linux) são lidas diretamente do disco físico com Administrador.

![Aba Sistemas de Arquivos Linux e macOS](docs/screenshots/08_fs_linux_macos.png)

---

### 11. Mídias Removíveis (Pendrives, Cartões SD/microSD e USB)
- **Detecção completa:** modelo, serial, conexão (USB/SD/MMC), tipo de mídia, tabela de partições, volumes, espaço livre, saúde informada pelo Windows e estado de **proteção contra escrita**.
- **Diagnóstico:** SMART quando o controlador USB repassa os dados (temperatura, horas, desgaste, setores realocados), **teste de velocidade** (escrita/leitura sequencial e 4K) e **varredura de superfície** não destrutiva.
- **Manutenção:** **chkdsk** somente leitura, **formatar** em exFAT/NTFS/FAT32, **apagar e reparticionar** (MBR/GPT), **proteger/desproteger escrita** e **ejetar com segurança**.
- **Apagamento seguro:** `clean all` (sobrescreve todos os setores com zeros) ou **SANITIZE BLOCK** via smartctl, com confirmação digitada.
- **Criar USB bootável:** grava ISO/IMG crua na mídia (estilo Rufus) com barra de progresso, validação de capacidade e bloqueio de discos de sistema.
- **Análise de espaço:** mostra as maiores pastas e a contagem de arquivos da mídia.

---

### 12. Time Machine Local (VSS)
- Cria snapshots instantâneos de um volume com `Win32_ShadowCopy`.
- Lista, monta como pasta (`mklink /d`), desmonta e exclui snapshots.
- Restaura arquivos individuais de qualquer snapshot para o local desejado.
- Cria pontos de restauração do sistema.
- **Requer Administrador** para criar/montar/excluir.

![Aba Time Machine](docs/screenshots/10_timemachine.png)

---

### 13. Busca Instantânea (MFT/USN + índice SQLite)
- Lê diretamente a **MFT do NTFS** (somente leitura) quando executado como Administrador — milhões de arquivos em segundos.
- Sem Administrador, cria um **índice persistente em SQLite** por varredura de nomes, com fallback automático.
- Busca por nome/caminho, categoria, tamanho mínimo/máximo e idade.
- **Linguagem natural:** `videos acima de 1 GB sem abrir há 2 anos`, `fotos maiores que 500 MB`, `documentos antigos há 30 dias`.
- Exporta resultados em CSV e abre o arquivo/pasta direto no Explorer.

![Aba Busca Instantânea](docs/screenshots/11_busca.png)

---

### 14. Monitor ao Vivo e Diagnóstico de Lentidão
- Mede leitura/escrita por disco e por processo, IOPS, latência, ocupação, CPU e RAM.
- Gráfico de histórico em tempo real.
- **Veredito automático:** aponta volume cheio, disco saturado, processo consumindo I/O, temperatura alta, memória pressionada e outros gargalos.

![Aba Monitor ao Vivo](docs/screenshots/12_monitor.png)

---

### 15. Backup Incremental Verificado
- Copia apenas arquivos novos/alterados para **partes ZIP** com manifesto.
- **SHA-256 por arquivo** e verificação completa sob demanda.
- **Restauração granular** (arquivo ou seleção) para qualquer pasta.
- **Criptografia AES-GCM por chunks** com senha (PBKDF2), sem carregar arquivos inteiros na memória.
- Funciona com destino em outro disco, HD externo ou pendrive.

![Aba Backup Verificado](docs/screenshots/13_backup.png)

---

### 16. Fotos Semelhantes
- Calcula **dHash** e agrupa por distância de Hamming usando **BK-tree**.
- Encontra cópias redimensionadas, prints, fotos em sequência e edições leves.
- Mostra prévia do grupo, mantém a maior resolução e envia as extras para a **Lixeira** com confirmação.

![Aba Fotos Semelhantes](docs/screenshots/14_fotos.png)

---

### 17. Disk Passport (PDF/HTML)
- Relatório profissional com dados do sistema, discos, SMART, partições, mídias, risco e recomendações.
- Exporta **PDF** (reportlab) ou **HTML** autocontido.
- Útil para laudos, venda de equipamento, suporte e histórico.

---

### 18. CLI `gdd`
O pacote inclui `gdd.exe` (console) para scripts e automação:

```bash
gdd --version
gdd scan C:\Users\Regis --json
gdd health --json
gdd search C: "videos acima de 1 GB" --build
gdd search C: "documentos antigos há 30 dias" --category documentos --json
gdd report DiskPassport.pdf
gdd backup D:\Fotos E:\Backup --verify
gdd backup D:\Fotos E:\Backup --password "minha-senha" --verify
gdd media --json
gdd monitor --seconds 5
gdd diagnose
gdd photos D:\Fotos --threshold 6
gdd update --download
```

Todos os comandos aceitam `--json` quando faz sentido, para integração com PowerShell, Python ou agendadores.

---

## Download e Instalação (Windows 11)

Baixe na página de **[Releases](https://github.com/regispadua/GestorDeDisco/releases)**:

- **`GestorDeDisco_Setup_v6.0.exe`** — Instalador completo (pede UAC, fecha versões anteriores abertas, instala o app + CLI `gdd` e cria atalhos no Desktop e Menu Iniciar).
- **`GestorDeDisco_v6.0.exe`** — Versão portátil (*standalone*), pronta para rodar sem instalar.
- **`gdd.exe`** — CLI portátil (opcional; também incluída no instalador).

> **Nota:** Funções de sistema (BitLocker, Clonagem física, VHDX, MBR→GPT, Redimensionar/Formatar, leitura de discos sem letra, gravação de ISO, Time Machine/VSS, MFT e Teste de Superfície) exigem privilégios de Administrador — clique em **"Reiniciar como Administrador (UAC)"** no topo da janela quando necessário. **Formatar, reparticionar, gravar ISO e apagar com segurança destroem todos os dados da mídia** e pedem confirmação digitada.

### Requisitos
- Windows 11 (ou Windows 10 64-bit)
- 4 GB de RAM (8 GB recomendado para indexar volumes grandes)
- `smartctl.exe` e `drivedb.h` já vêm embutidos nos executáveis

---

## Executar pelo Código-Fonte

```bash
pip install psutil matplotlib send2trash pillow pystray reportlab cryptography
python disk_manager.py
```

### CLI pelo código-fonte

```bash
python gdd_cli.py --help
python gdd_cli.py scan .
python gdd_cli.py monitor --seconds 3
```

### Compilar Executável + CLI + Instalador

```bash
pyinstaller --noconfirm GestorDeDisco_v6.0.spec
pyinstaller --noconfirm GestorDeDisco_Setup_v6.0.spec
```

O primeiro comando gera `dist/GestorDeDisco_v6.0.exe` (GUI) e `dist/gdd.exe` (CLI). O segundo gera o instalador `dist/GestorDeDisco_Setup_v6.0.exe` com os dois embutidos.

---

## Estrutura do Projeto

| Arquivo | Função |
|---|---|
| `disk_manager.py` | Interface Tkinter, dashboard, sidebar, abas e integração |
| `disk_core.py` | Constantes, SMART, partições, histórico e utilitários |
| `disk_tools.py` | Benchmark, superfície, clonagem, BitLocker, VHDX, VSS |
| `disk_filesystems.py` | Leitura de ext2/3/4 e detecção de FS |
| `disk_media.py` | Mídias removíveis, formatação, ISO e apagamento seguro |
| `disk_timemachine.py` | Snapshots VSS, montagem e restauração |
| `disk_mft.py` | Parser NTFS/MFT, índice SQLite e busca natural |
| `disk_monitor.py` | Amostragem de I/O e diagnóstico de lentidão |
| `disk_backup.py` | Backup incremental ZIP/AES-GCM e restauração |
| `disk_photos.py` | dHash, BK-tree e agrupamento de fotos |
| `disk_report.py` | Disk Passport PDF/HTML |
| `disk_updater.py` | Atualizações via GitHub Releases |
| `gdd_cli.py` | Interface de linha de comando |
| `installer.py` | Instalador gráfico |

---

## Segurança e Privacidade

- Nenhum dado sai do computador, exceto a consulta pública de versão na API do GitHub.
- Índices, históricos e configurações ficam em `%LOCALAPPDATA%\GestorDeDisco`.
- Senhas de backup não são gravadas; são usadas apenas para derivar a chave AES-GCM.
- Operações destrutivas exigem confirmação explícita.
- **Sem assinatura digital:** o SmartScreen pode alertar. O código é aberto para auditoria.

---

## Autor

**Regis Padua** — Versão `6.0` (30/11/2026)

Repositório: [github.com/regispadua/GestorDeDisco](https://github.com/regispadua/GestorDeDisco)
