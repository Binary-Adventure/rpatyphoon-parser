import logging
import sys

from source.database.constants import init_dirs

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')

USAGE = 'usage: python -m source <cache | load | validate>'


if __package__ == 'source' and __name__ == '__main__':
    init_dirs()
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    if command == 'cache':
        from source.database.create_temp import update_cache
        update_cache()
    elif command == 'load':
        from source.database.core import init_tables, fill_db
        init_tables()
        print(fill_db())
    elif command == 'validate':
        from source.validate import main
        main()
    else:
        print(USAGE)
