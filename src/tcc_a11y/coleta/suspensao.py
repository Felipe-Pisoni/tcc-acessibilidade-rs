"""Medição do tempo suspenso pelos relógios do Windows."""

import ctypes


def relogios() -> tuple[int, int]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetTickCount64.argtypes = []
    kernel.GetTickCount64.restype = ctypes.c_ulonglong
    kernel.QueryUnbiasedInterruptTime.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
    kernel.QueryUnbiasedInterruptTime.restype = ctypes.c_int
    imparcial = ctypes.c_ulonglong()
    decorrido = kernel.GetTickCount64()
    if not kernel.QueryUnbiasedInterruptTime(ctypes.byref(imparcial)):
        raise ctypes.WinError(ctypes.get_last_error())
    # O relógio imparcial usa unidades de 100 ns; ambos são devolvidos em ms.
    return decorrido, imparcial.value // 10_000


def segundos_suspenso(antes: tuple[int, int], depois: tuple[int, int]) -> float:
    decorrido = depois[0] - antes[0]
    ativo = depois[1] - antes[1]
    return max(0.0, (decorrido - ativo) / 1000)
