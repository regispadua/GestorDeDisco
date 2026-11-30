# Gestor de Disco

Aplicativo Windows para análise de espaço em disco (estilo TreeSize) e análise de saúde de discos (SMART), em um único programa.

## Funcionalidades

- **Espaço em disco:** analisa pastas e discos, lista por tamanho, gráfico de barras, exporta CSV/HTML.
- **Saúde do disco:** leitura SMART via smartctl (temperatura, horas de uso, atributos), histórico com gráfico de tendência.
- **Duplicatas:** busca arquivos duplicados por tamanho e hash, com progresso por diretório.
- **Limpeza:** localiza arquivos grandes (>=100 MB) e envia para a Lixeira com segurança.
- **Botão Parar:** interrompe qualquer análise em andamento.
- **Instalador:** instalador .exe com UAC, atalhos e desinstalador.

## Capturas de tela

<!-- Adicione capturas em docs/screenshots/ -->
![Espaço em disco](docs/screenshots/espaco.png)
![Saúde do disco](docs/screenshots/saude.png)
![Duplicatas](docs/screenshots/duplicatas.png)
![Limpeza](docs/screenshots/limpeza.png)

## Requisitos

- Windows 10/11
- (Opcional) smartmontools instalado em `C:\Program Files\smartmontools` para saúde SMART completa.

## Instalação

Baixe o instalador na [página de releases](https://github.com/regispadua/GestorDeDisco/releases) e execute `GestorDeDisco_Setup_vX.Y.Z.exe`.

## Compilação

```bat
pip install pyinstaller psutil squarify matplotlib send2trash
python -m PyInstaller --noconfirm --onefile --windowed --name GestorDeDisco_v3.1 --hidden-import squarify --hidden-import matplotlib --hidden-import send2trash disk_manager.py
python -m PyInstaller --noconfirm --onefile --windowed --name GestorDeDisco_Setup_v3.1 --hidden-import psutil --add-data "dist/GestorDeDisco_v3.1.exe;." installer.py
```

## Autor

Regis Padua
