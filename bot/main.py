import json
import logging
import os
import sys
import time

import pandas as pd
import requests
from dotenv import load_dotenv

# Allow running as script from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from price_loaders.tradingview import load_asset_price
from bot.strategies import (
    upper_strat, down_strat, ema_strat,
    range_strat, rsi_strat, bollinger_bands_strat, macd_rsi_strat,
)

load_dotenv()

LOG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bot.log')
CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config.json')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_CHANNEL_ID = os.getenv('TELEGRAM_CHANNEL_ID')


def load_config():
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)


def send_telegram(text: str):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHANNEL_ID:
        logger.warning('Telegram credentials not set in .env')
        return
    url = f'https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage'
    r = requests.post(url, data={'chat_id': TELEGRAM_CHANNEL_ID, 'text': text}, timeout=10)
    if r.status_code != 200:
        logger.error(f'Telegram error: {r.text}')


def notify(msg: str):
    logger.info(msg)
    send_telegram(msg)


def run_bot():
    logger.info('=== Bot started ===')
    while True:
        config = load_config()
        tickers = config['tickers']
        sc = config['strategies']
        interval = config.get('check_interval', 5)
        timeframe = config.get('timeframe', '1H')
        lookback = config.get('lookback_bars', 500)

        signals = 0

        for ticker in tickers:
            try:
                data = load_asset_price(ticker, lookback, timeframe, None)
                data['time'] = pd.to_datetime(data['time'], unit='s')
                price = data['close'].iloc[-1]

                s = sc.get('upper_strat', {})
                if s.get('enabled'):
                    hit, change = upper_strat(data, s.get('threshold', 0.00003))
                    if hit:
                        notify(f"↑ {ticker}: рост на {round(change, 4)}, цена {price}")
                        signals += 1

                s = sc.get('down_strat', {})
                if s.get('enabled'):
                    hit, change = down_strat(data, s.get('threshold', 0.00003))
                    if hit:
                        notify(f"↓ {ticker}: падение на {round(change, 4)}, цена {price}")
                        signals += 1

                s = sc.get('ema_strat', {})
                if s.get('enabled'):
                    sig = ema_strat(data, s.get('short_period', 10), s.get('long_period', 40))
                    if sig:
                        notify(f"EMA {ticker}: {sig}, цена {price}")
                        signals += 1

                s = sc.get('range_strat', {})
                if s.get('enabled'):
                    sig = range_strat(data, s.get('long_period', 120))
                    if sig:
                        notify(f"SMA Range {ticker}: {sig}, цена {price}")
                        signals += 1

                s = sc.get('rsi_strat', {})
                if s.get('enabled'):
                    sig = rsi_strat(data, s.get('period', 14),
                                    s.get('overbought', 70), s.get('oversold', 30))
                    if sig:
                        notify(f"RSI {ticker}: {sig}, цена {price}")
                        signals += 1

                s = sc.get('bollinger_bands_strat', {})
                if s.get('enabled'):
                    sig = bollinger_bands_strat(data, s.get('period', 20), s.get('std_dev', 2))
                    if sig:
                        notify(f"BB {ticker}: {sig}, цена {price}")
                        signals += 1

                s = sc.get('macd_rsi_strat', {})
                if s.get('enabled'):
                    sig = macd_rsi_strat(
                        data,
                        s.get('macd_short', 12), s.get('macd_long', 26), s.get('macd_signal', 9),
                        s.get('rsi_period', 14), s.get('rsi_overbought', 70), s.get('rsi_oversold', 30),
                    )
                    if sig:
                        notify(f"MACD+RSI {ticker}: {sig}, цена {price}")
                        signals += 1

            except Exception as e:
                logger.error(f'Error on {ticker}: {e}')

        logger.info(f'Scan complete. Signals: {signals}')
        time.sleep(interval)


if __name__ == '__main__':
    run_bot()
