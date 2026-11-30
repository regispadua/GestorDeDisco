# Gestor de Disco v5.1

Suite completa de gestão de armazenamento, diagnóstico SMART/NVMe, partições, benchmark, clonagem, backup montável em VHDX, análise/descriptografia BitLocker, leitura de sistemas de arquivos Linux/macOS e gestão completa de mídias removíveis para **Windows 11**.

---

## Principais Funcionalidades

### 1. Análise de Espaço em Disco (estilo TreeSize)
- Varredura paralela por pastas (`os.scandir` multi-thread) com botão **Parar** e **drill-down** por duplo clique.
- Exibe tamanho, `%` do diretório pai, quantidade de arquivos e data de modificação.
- **3 modos de gráfico:** Top 15 Pastas (barras horizontais), Distribuição por Tipo de Arquivo (rosca) e Ocupação das Partições.
- Exportação em **CSV**, **HTML** e **JSON**, além de **Snapshots (Antes × Depois)** para medir o espaço liberado.

![Aba Espaço em Disco](docs/screenshots/01_espaco.png)

---

### 2. Saúde do Disco (SMART + NVMe + Histórico)
- **SMART portátil embutido:** `smartctl.exe` e `drivedb.h` já empacotados dentro do executável — funciona em qualquer PC com Windows 11 sem instalação externa, com fallback automático para WMI.
- Parsing via **JSON (`smartctl -j -a`)** com suporte completo a **HDD, SSD SATA e SSD NVMe** (Desgaste / *Percentage Used*, Reserva Disponível, TBW, erros de mídia e múltiplos sensores).
- Mapeamento automático **Disco Físico ↔ Partições (`C:`, `D:`, `E:`)**, **Score Preditivo (0–100%)**, medidor visual, alertas configuráveis de temperatura, auto-testes SMART (`short`/`long`) e histórico persistente em SQLite (`%LOCALAPPDATA%\GestorDeDisco`) com gráfico de tendência.

![Aba Saúde SMART](docs/screenshots/02_saude_smart.png)

---

### 3. Partições & Conversões
- Lista todas as partições com tabela (**GPT/MBR**), sistema de arquivos, espaço livre e verificação de **Alinhamento 4K** para SSDs.
- **Validar e Converter MBR → GPT** sem perda de dados (`mbr2gpt.exe`).
- **Converter FAT32 → NTFS** sem formatar (`convert.exe`).
- **Redimensionar Partição** (com consulta aos limites mínimo/máximo suportados), **Formatar Volume** (`NTFS`, `exFAT`, `FAT32`, com trava contra formatar `C:`) e **Renomear Rótulo**.

![Aba Partições e Conversões](docs/screenshots/03_particoes.png)

---

### 4. Duplicatas & Limpeza Inteligente
- **Duplicatas:** busca em passada única com **pré-hash (4 KB iniciais + 4 KB finais)** antes do MD5 completo, mantendo o mais novo e enviando duplicados em lote para a Lixeira.
- **Limpeza:** busca arquivos grandes com filtros por tamanho mínimo (`50 MB` a `1 GB`) e idade (`> 30 dias`, `> 180 dias`, `> 1 ano`), além de limpeza rápida de `%TEMP%`.

---

### 5. Benchmark & Teste de Superfície
- **Benchmark (estilo CrystalDiskMark):** mede escrita sequencial, leitura sequencial e leitura aleatória 4K (IOPS e MB/s), apagando o arquivo temporário automaticamente.
- **Teste de Superfície:** leitura não-destrutiva em blocos do disco físico com mapa visual de latência (verde `< 30 ms`, amarelo `30–150 ms`, laranja `> 150 ms`, vermelho erro).

![Aba Benchmark e Superfície](docs/screenshots/04_benchmark_superficie.png)

---

### 6. Clonagem & Backup em VHDX Montável
- **Backup em `.VHDX` Montável:** cria e atualiza discos virtuais dinâmicos via `diskpart` + `robocopy` (compatível com Windows 11 Home e Pro), com suporte a **Backup Incremental** e botões **Montar / Desmontar VHDX** para abrir no Explorer.
- **Agendamento:** cria tarefa diária no Agendador de Tarefas do Windows (`schtasks`).
- **Clonagem Setor-a-Setor & Imagem `.IMG`:** clona disco físico ou gera imagem bruta com **trava de segurança** que impede sobrescrever o disco de boot/Windows.
- **Cópia Inteligente:** espelhamento apenas dos arquivos existentes (permite migrar para SSD menor se os dados couberem).

![Aba Clonagem e Backup VHDX](docs/screenshots/05_clonagem_vhdx.png)

---

### 7. Criptografia (BitLocker)
- Avalia todos os volumes do Windows 11: status da conversão, `%` criptografado, algoritmo (`XTS-AES 128/256`), proteção, bloqueio e protetores (`TPM`, senha de recuperação).
- Consulta protetores e chave de recuperação sob demanda (sem gravar em disco), permite **Suspender / Retomar Proteção** e **Descriptografar Disco** oficialmente via `manage-bde -off`.

![Aba Criptografia BitLocker](docs/screenshots/06_bitlocker.png)

---

### 8. Segurança & Recuperação (VSS)
- **Limpeza Segura de Espaço Livre (*Secure Wipe*):** sobrescreve apenas blocos livres (1 passada com zeros ou 3 passadas DoD aleatórias) sem tocar nos arquivos existentes.
- **Destruidor de Arquivos (*Shredder*):** sobrescreve e remove permanentemente arquivos sensíveis.
- **Cópias de Sombra (VSS):** lista pontos de versões anteriores disponíveis no Windows.

![Aba Segurança e VSS](docs/screenshots/07_seguranca_vss.png)

---

### 9. Sistemas de Arquivos Linux & macOS
- **Detecção por superbloco**, sem instalar drivers ou WSL: **ext2, ext3, ext4, Btrfs, XFS, F2FS, Linux Swap, LUKS**, **APFS (macOS), HFS+/HFSX**, além de **ISO 9660, UDF, NTFS, exFAT, FAT32 e ReFS**.
- Mostra rótulo, UUID, tamanho, espaço livre, tamanho de bloco, recursos (extents, 64-bit, journal, metadata_csum) e se o volume está **criptografado (LUKS/FileVault)**.
- **Navegador interno para ext2/ext3/ext4:** abre pastas, lista arquivos com tamanho/inode e **extrai arquivos ou árvores inteiras** para o Windows, inclusive a partir de **imagens `.img`/`.iso`**.
- Partições sem letra (típicas de Linux) são lidas diretamente do disco físico com Administrador.

![Aba Sistemas de Arquivos Linux e macOS](docs/screenshots/08_fs_linux_macos.png)

---

### 10. Mídias Removíveis (Pendrives, Cartões SD/microSD e USB)
- **Detecção completa:** modelo, serial, conexão (USB/SD/MMC), tipo de mídia, tabela de partições, volumes, espaço livre, saúde informada pelo Windows e estado de **proteção contra escrita**.
- **Diagnóstico:** SMART quando o controlador USB repassa os dados (temperatura, horas, desgaste, setores realocados), **teste de velocidade** (escrita/leitura sequencial e 4K) e **varredura de superfície** não destrutiva.
- **Manutenção:** **chkdsk** somente leitura, **formatar** em exFAT/NTFS/FAT32, **apagar e reparticionar** (MBR/GPT), **proteger/desproteger escrita** e **ejetar com segurança**.
- **Criar USB bootável:** grava ISO/IMG crua na mídia (estilo Rufus) com barra de progresso, validação de capacidade e bloqueio de discos de sistema.
- **Análise de espaço:** mostra as maiores pastas e a contagem de arquivos da mídia.

---

## Download e Instalação (Windows 11)

Baixe na página de **[Releases](https://github.com/regispadua/GestorDeDisco/releases)**:

- **`GestorDeDisco_Setup_v5.1.exe`** — Instalador completo (pede UAC, fecha versões anteriores abertas e cria atalhos no Desktop e Menu Iniciar).
- **`GestorDeDisco_v5.1.exe`** — Versão portátil (*standalone*), pronta para rodar sem instalar.

> **Nota:** Funções de sistema (BitLocker, Clonagem física, VHDX, MBR→GPT, Redimensionar/Formatar, leitura de discos sem letra, gravação de ISO e Teste de Superfície) exigem privilégios de Administrador — clique em **"Reiniciar como Administrador (UAC)"** no topo da janela quando necessário. **Formatar, reparticionar e gravar ISO apagam todos os dados da mídia** e pedem confirmação digitada.

---

## Executar pelo Código-Fonte

```bash
pip install psutil matplotlib send2trash
python disk_manager.py
```

### Compilar Executável + Instalador

```bash
pyinstaller --noconfirm --onefile --windowed --name GestorDeDisco_v5.1 --add-binary "C:\Program Files\smartmontools\bin\smartctl.exe;." --add-data "C:\Program Files\smartmontools\bin\drivedb.h;." --hidden-import matplotlib --hidden-import send2trash --hidden-import disk_core --hidden-import disk_tools --hidden-import disk_filesystems --hidden-import disk_media disk_manager.py
pyinstaller --noconfirm --onefile --windowed --name GestorDeDisco_Setup_v5.1 --add-data "dist/GestorDeDisco_v5.1.exe;." --hidden-import psutil installer.py
```

---

## Autor
**Regis Padua** — Versão `5.1` (30/11/2026)
