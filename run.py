"""
MT5_python_connector.py

ตัวอย่างสคริปต์ Python เชื่อม MetaTrader5 (MT5) - ดึงข้อมูลราคา, ดูบัญชี, ส่งคำสั่งเทรด, ปิดคำสั่ง

คำแนะนำสั้น ๆ:
1. สคริปต์นี้ใช้ไลบรารี MetaTrader5 (pip install MetaTrader5)
2. ต้องรันบนเครื่องที่ติดตั้ง MT5 (Windows) และเปิดโปรแกรม MT5 ไว้
3. เปิด 'Allow automated trading' / 'Enable Algo Trading' ใน MT5
4. แก้ค่า login/password/server หรือตั้งเป็น environment variables

ปล. ไฟล์นี้เป็นตัวอย่างเพื่อศึกษา - ใช้งานกับบัญชีจริงต้องระมัดระวัง (risk management)
"""


import os
import time
import logging
from typing import Optional, Dict, Any

import MetaTrader5 as mt5
import pandas as pd

# ------------------ Configuration ------------------
# แนะนำให้เก็บข้อมูลสำคัญเป็น env vars หรือ config file
MT5_LOGIN = os.getenv('MT5_LOGIN')        # ตัวอย่าง: '12345678'
MT5_PASSWORD = os.getenv('MT5_PASSWORD')  # รหัส
MT5_SERVER = os.getenv('MT5_SERVER')      # ตัวอย่าง: 'Broker-Demo'
MT5_PATH = os.getenv('MT5_PATH')          # ตัวอย่าง: 'C:\\Program Files\\MetaTrader 5\\terminal64.exe'

# ตั้งค่า logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# ------------------ Helper functions ------------------

def initialize(mt5_path: Optional[str] = None) -> bool:
    """Initialize MT5. ถ้ามี mt5_path สามารถใส่ path ของเทอร์มินัลได้"""
    if mt5_path:
        ok = mt5.initialize(path=mt5_path)
    else:
        ok = mt5.initialize()
    if not ok:
        logger.error(f"mt5.initialize() failed, error = {mt5.last_error()}")
        return False
    logger.info("MT5 initialized")
    return True


def login(account: int, password: str, server: str) -> bool:
    """Login ไปยังโบรคเกอร์ (ต้องทำหลัง initialize)"""
    res = mt5.login(account, password=password, server=server)
    if not res:
        logger.error(f"MT5 login failed: {mt5.last_error()}")
        return False
    logger.info(f"Logged in to account {account}")
    return True


def shutdown():
    mt5.shutdown()
    logger.info('MT5 shutdown')


# ------------------ Market / Account Data ------------------

def get_rates(symbol: str, timeframe: int, n: int = 100) -> pd.DataFrame:
    """ดึงแท่งเทียนล่าสุด n แท่ง (return pandas DataFrame)
    timeframe: เช่น mt5.TIMEFRAME_M1, mt5.TIMEFRAME_H1
    """
    if not mt5.symbol_select(symbol, True):
        logger.warning(f"symbol_select failed for {symbol}")
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, n)
    if rates is None or len(rates) == 0:
        logger.error(f"No rates for {symbol} ({mt5.last_error()})")
        return pd.DataFrame()
    df = pd.DataFrame(rates)
    df['time'] = pd.to_datetime(df['time'], unit='s')
    return df


def get_account_info() -> Dict[str, Any]:
    ai = mt5.account_info()
    if ai is None:
        logger.error(f"account_info() failed: {mt5.last_error()}")
        return {}
    return ai._asdict()


# ------------------ Trading functions ------------------

def place_order_market(symbol: str, lot: float, order_type: str = 'BUY', deviation: int = 20,
                       sl: Optional[float] = None, tp: Optional[float] = None) -> Dict[str, Any]:
    """ส่งคำสั่งตลาด (market order). order_type = 'BUY' หรือ 'SELL'"""
    symbol_info = mt5.symbol_info(symbol)
    if symbol_info is None:
        return {'retcode': -1, 'comment': f'Unknown symbol {symbol}'}
    if not symbol_info.visible:
        mt5.symbol_select(symbol, True)

    if order_type.upper() == 'BUY':
        mt_type = mt5.ORDER_TYPE_BUY
        price = mt5.symbol_info_tick(symbol).ask
    elif order_type.upper() == 'SELL':
        mt_type = mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(symbol).bid
    else:
        return {'retcode': -1, 'comment': 'order_type must be BUY or SELL'}

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": float(lot),
        "type": mt_type,
        "price": price,
        "deviation": deviation,
        "magic": 234000,
        "comment": "py_mt5_market_order",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    # เพิ่ม SL/TP ถ้ามี
    if sl is not None:
        request['sl'] = float(sl)
    if tp is not None:
        request['tp'] = float(tp)

    result = mt5.order_send(request)
    logger.info(f"order_send result: {result}")
    return result._asdict() if hasattr(result, '_asdict') else dict(result)


def close_position(ticket: int) -> Dict[str, Any]:
    """ปิดตำแหน่งด้วย ticket (position.ticket)"""
    pos = mt5.positions_get(ticket=ticket)
    if not pos:
        return {'retcode': -1, 'comment': f'Position {ticket} not found'}
    pos = pos[0]
    symbol = pos.symbol
    volume = pos.volume
    # เลือกราคา
    if pos.type == mt5.ORDER_TYPE_BUY:
        price = mt5.symbol_info_tick(symbol).bid
        order_type = mt5.ORDER_TYPE_SELL
    else:
        price = mt5.symbol_info_tick(symbol).ask
        order_type = mt5.ORDER_TYPE_BUY

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": volume,
        "type": order_type,
        "position": int(pos.ticket),
        "price": price,
        "deviation": 20,
        "magic": 234000,
        "comment": "py_mt5_close_position",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
    result = mt5.order_send(request)
    logger.info(f"close position result: {result}")
    return result._asdict() if hasattr(result, '_asdict') else dict(result)


# ------------------ Example usage ------------------
if __name__ == '__main__':
    # ถ้าไม่มี env vars, ถาม input (สะดวกสำหรับทดลอง)
    if MT5_LOGIN is None:
        MT5_LOGIN = input('MT5 login (account number): ').strip()
    if MT5_PASSWORD is None:
        MT5_PASSWORD = input('MT5 password: ').strip()
    if MT5_SERVER is None:
        MT5_SERVER = input('MT5 server: ').strip()

    # แปลง login เป็น int ถ้าเป็นตัวเลข
    try:
        account_num = int(MT5_LOGIN)
    except Exception:
        account_num = MT5_LOGIN  # บาง broker อาจต้องใช้ string

    # ถ้าไม่มี MT5_PATH ให้ถามหา path
    mt5_path = MT5_PATH
    if mt5_path is None:
        mt5_path = input('MT5 terminal path (เช่น C:\\Program Files\\MetaTrader 5\\terminal64.exe หรือเว้นว่างถ้าติดตั้งแบบปกติ): ').strip()
        if not mt5_path:
            mt5_path = None

    if not initialize(mt5_path):
        raise SystemExit('Cannot initialize MT5')

    if not login(account_num, MT5_PASSWORD, MT5_SERVER):
        shutdown()
        raise SystemExit('Login failed')

    # ตัวอย่าง: ดึงข้อมูลบัญชี
    acct = get_account_info()
    logger.info(f"Account info: {acct}")

    # ตัวอย่าง: ดึงราคา XAUUSD H1 100 แท่ง
    df = get_rates('XAUUSD', mt5.TIMEFRAME_H1, 100)
    if not df.empty:
        logger.info(df.tail(3).to_string(index=False))

    # ตัวอย่าง: ส่งคำสั่งซื้อทดลอง (commented-out by default)
    # res = place_order_market('XAUUSD', lot=0.01, order_type='BUY', sl=None, tp=None)
    # logger.info(res)

    # ตัวอย่าง: list positions
    positions = mt5.positions_get()
    if positions is not None:
        logger.info(f"Open positions count: {len(positions)}")
        for p in positions:
            logger.info(p)

    # อย่าลืม shutdown
    shutdown()

    logger.info('Script finished')
