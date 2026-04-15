from __future__ import annotations

import sys

from bot.launcher import main


if __name__ == "__main__":
    # EXE kullanımında varsayılan davranış: sadece trading botu çalıştır.
    # Kullanıcı manuel argüman verdiyse ona dokunma (örn: --mode all).
    if "--mode" not in sys.argv:
        sys.argv.extend(["--mode", "bot"])
    main()
