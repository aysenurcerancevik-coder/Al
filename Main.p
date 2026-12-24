import sys
from dotenv import load_dotenv
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest

def main():
    load_dotenv()
    api_key = os.getenv("ALPACA_API_KEY")

    secret_key = os.getenv("ALPACA_SECRET_KEY")

    client = TradingClient(api_key, secret_key, paper=True)
    client.get_account()

    order_data = MarketOrderRequest(
        symbol="AAPL",
        qty=1,
        side=OrderSide.BUY,
        time_in_force=TimeInForce.DAY,
    )
    client.submit_order(order_data=order_data)

if __name__ == "__main__":
    main()
