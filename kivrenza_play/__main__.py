import sys
from . import main, worker

if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        sys.exit(worker())
    else:
        main()
