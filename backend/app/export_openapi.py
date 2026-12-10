import argparse
import json
from pathlib import Path

from .main import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    path = parser.parse_args().output
    path.write_text(json.dumps(create_app().openapi(), ensure_ascii=False, sort_keys=True, indent=2) + '\n',
                    encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
