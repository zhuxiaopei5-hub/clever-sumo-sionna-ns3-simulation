# 成功接收层统计

这组数据仅覆盖成功接收包，逐包DR使用成功接收并集作分母。

```text
## PRR (mean over seeds)
case | 802.11p | NR-V2X
A3 | 0.721 (n=3) | 0.958 (n=3)
B | 0.676 (n=3) | 0.929 (n=3)
C | 0.698 (n=3) | 0.723 (n=3)

## SINR of received packets [dB] and NLOS share
A3 DSRC: n=68186 mean=38.49 stdev=9.52 nlos_share=0.065
A3 NR-V2X: n=87016 mean=32.30 stdev=15.27 nlos_share=0.370
B DSRC: n=63166 mean=38.03 stdev=10.30 nlos_share=0.063
B NR-V2X: n=85669 mean=32.18 stdev=15.37 nlos_share=0.361
C DSRC: n=65593 mean=32.20 stdev=12.93 nlos_share=0.112
C NR-V2X: n=61234 mean=33.49 stdev=13.83 nlos_share=0.139

## Packet-reception DR (per-seed mean)
B vs C DSRC: 0.225 (n=3)
B vs C NR-V2X: 0.365 (n=3)
```
