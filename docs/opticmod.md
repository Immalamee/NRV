# Завершение программ NRV1

Код возврата сам по себе не подтверждает успех. Адаптер проверяет выходные файлы текущего запуска.

## OpticMod.exe

static main entry @0040DBAB ends with EAX=1 @0040DFFF; success still requires fresh validated artifacts

## opticmod2.exe

CRT dispatch pointer 0x4350EC, main 0x423398; EAX=1 at 0x423957 before RET at 0x42396C

## 3dwf.exe

CRT main pointer at 0x42A0EC, 0x4194FC; epilogue 0x4196DF..0x4196E5 does not assign EAX; native web launcher relies on progress/output
