"""Unsigned Hedera SDK transaction construction for the approved route."""

from hiero_sdk_python.account.account_allowance_approve_transaction import AccountAllowanceApproveTransaction
from hiero_sdk_python.account.account_id import AccountId
from hiero_sdk_python.contract.contract_execute_transaction import ContractExecuteTransaction
from hiero_sdk_python.contract.contract_id import ContractId
from hiero_sdk_python.tokens.token_associate_transaction import TokenAssociateTransaction
from hiero_sdk_python.tokens.token_id import TokenId

from .config import HBAR_SCALE, USDC_SCALE, WEIBARS_PER_TINYBAR, atomic, long_zero
from .rpc import RpcError, quantity


def unsigned_transaction(operation, dex, deployment, account_id, swap, *, gas=None):
    """Build only. The caller must establish native fee and deployment evidence."""
    long_zero(account_id)
    account = AccountId.from_string(account_id)
    token = TokenId.from_string(deployment.usdc)
    router = long_zero(deployment.router)
    if router != dex.router or long_zero(deployment.usdc) != dex.usdc:
        raise RpcError("native transaction deployment does not match the client")
    if operation == "associate_usdc":
        transaction = TokenAssociateTransaction().set_account_id(account).set_token_ids([token])
    elif operation == "approve_usdc":
        if swap.side != "BUY" or not 0 < swap.usdc_limit <= atomic(dex.settings.allowance_cap, USDC_SCALE):
            raise RpcError("unsafe USDC approval amount")
        transaction = AccountAllowanceApproveTransaction().approve_token_allowance(
            token, account, AccountId.from_string(deployment.router), swap.usdc_limit
        )
    elif operation == "swap":
        if type(gas) is not int or gas <= 0 or swap.transaction["to"] != router:
            raise RpcError("invalid native swap gas or target")
        amount, remainder = divmod(quantity(swap.transaction["value"]), WEIBARS_PER_TINYBAR)
        if remainder:
            raise RpcError("swap payable amount is not a whole tinybar")
        transaction = ContractExecuteTransaction(
            contract_id=ContractId.from_string(deployment.router),
            gas=gas,
            amount=amount,
            function_parameters=bytes.fromhex(swap.transaction["data"][2:]),
        )
    else:
        raise ValueError("unrecognized native operation")
    transaction.transaction_fee = atomic(dex.settings.fee_cap, HBAR_SCALE)
    return transaction
