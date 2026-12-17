# 成功接收层统计

这组数据仅覆盖成功接收包，逐包DR使用成功接收并集作分母。

```text
## PRR (mean over seeds)
case | 802.11p | NR-V2X
A3 | 0.725 (n=3) | 0.958 (n=3)
B | 0.671 (n=3) | 0.937 (n=3)
C | 0.798 (n=3) | 0.875 (n=3)

## SINR of received packets [dB] and NLOS share
A3 DSRC: n=69708 mean=36.28 stdev=11.22 nlos_share=0.000
A3 NR-V2X: n=90525 mean=33.05 stdev=14.68 nlos_share=0.300
B DSRC: n=64012 mean=35.94 stdev=11.74 nlos_share=0.000
B NR-V2X: n=88352 mean=33.20 stdev=14.59 nlos_share=0.294
C DSRC: n=79161 mean=29.41 stdev=11.76 nlos_share=0.225
C NR-V2X: n=82724 mean=32.03 stdev=11.85 nlos_share=0.272

## Packet-reception DR (per-seed mean)
B vs C DSRC: 0.328 (n=3)
B vs C NR-V2X: 0.219 (n=3)
```
