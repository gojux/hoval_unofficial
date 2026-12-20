"""Minimal Modbus TCP server standing in for the heat pump controller in E2E tests.

All registers read as zero, which is a valid state for every entity the
integration creates.

Like some controllers do for registers they don't have, the server can
leave reads unanswered: writing a first and last address to SILENT_FIRST /
SILENT_LAST makes it never answer a read overlapping that range (0 / 0:
none).
"""
import asyncio

from pymodbus.server import StartAsyncTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

REGISTER_COUNT = 65536
UNIT_ID = 1
SILENT_FIRST = 65000
SILENT_LAST = 65001
READ_FUNCTION_CODES = (3, 4)

silent_range = {SILENT_FIRST: 0, SILENT_LAST: 0}


async def on_request(function_code, start_address, address, count, registers, set_values):
    """Keep track of the silent range and leave reads of it unanswered."""
    if set_values is not None:
        for written, value in enumerate(set_values, address):
            if written in silent_range:
                silent_range[written] = value
    elif function_code in READ_FUNCTION_CODES:
        first, last = silent_range[SILENT_FIRST], silent_range[SILENT_LAST]
        if first and address <= last and address + count - 1 >= first:
            await asyncio.Event().wait()


def bits() -> list[SimData]:
    return [SimData(0, values=[False] * REGISTER_COUNT, datatype=DataType.BITS)]


def registers() -> list[SimData]:
    return [SimData(0, values=[0] * REGISTER_COUNT, datatype=DataType.REGISTERS)]


async def main() -> None:
    # Coils, discrete inputs, holding registers and input registers, each
    # with addresses of its own.
    device = SimDevice(
        UNIT_ID,
        simdata=(bits(), bits(), registers(), registers()),
        action=on_request,
    )
    await StartAsyncTcpServer(device, address=("0.0.0.0", 502))


if __name__ == "__main__":
    asyncio.run(main())
