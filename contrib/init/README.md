# systemd service

Copy `mvcd.service` to `/etc/systemd/system/mvcd.service`, then run:

```sh
systemctl daemon-reload
systemctl enable mvcd
systemctl start mvcd
```

The service expects the configuration at `/etc/mvc/mvc.conf` and the data
directory at `/var/lib/mvc`. `TimeoutStopSec=1800` allows large chainstate
caches to flush cleanly during shutdown.
