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


def transaction_body(transaction, payer, node, transaction_id, valid_seconds):
    """Build the exact single-node HAPI body before requesting a fee estimate."""
    from hiero_sdk_python.transaction.transaction_id import TransactionId

    long_zero(payer)
    long_zero(node)
    tx_id = TransactionId.from_string(transaction_id)
    if (str(tx_id.account_id) != payer or tx_id.scheduled
            or tx_id.to_string() != transaction_id or not 1 <= valid_seconds <= 180):
        raise RpcError("native transaction identity or validity is invalid")
    body = transaction.build_transaction_body()
    body.transactionID.CopyFrom(tx_id._to_proto())
    body.nodeAccountID.CopyFrom(AccountId.from_string(node)._to_proto())
    body.transactionValidDuration.seconds = valid_seconds
    return body


def sign_body(body_bytes, public_key, local_key_export):
    """Sign an exact prepared HAPI body using one independently matched key."""
    from hashlib import sha384

    from hiero_sdk_python.hapi.services import basic_types_pb2, transaction_contents_pb2, transaction_pb2

    from .wallet import match_account_key

    kind, key = match_account_key(local_key_export, public_key)
    signature = key.sign(body_bytes)
    signature_pair = basic_types_pb2.SignaturePair(pubKeyPrefix=public_key.to_bytes_raw())
    if kind == "ED25519":
        signature_pair.ed25519 = signature
    else:
        signature_pair.ECDSA_secp256k1 = signature
    signed = transaction_contents_pb2.SignedTransaction(
        bodyBytes=body_bytes, sigMap=basic_types_pb2.SignatureMap(sigPair=[signature_pair])
    ).SerializeToString()
    return transaction_pb2.Transaction(signedTransactionBytes=signed), sha384(signed).hexdigest(), kind



def prerequisite_fee_estimate(operation, dex, swap, mirror, profile):
    """Estimate one HAPI prerequisite with a signature-sized placeholder, never a real signature."""
    from hiero_sdk_python.hapi.services import basic_types_pb2, transaction_pb2
    from hiero_sdk_python.transaction.transaction_id import TransactionId

    if operation not in {"associate_usdc", "approve_usdc"}:
        raise ValueError("unsupported Hedera prerequisite fee estimate")
    payer, key_type, key = profile
    transaction = unsigned_transaction(operation, dex, dex.deployment, payer, swap)
    tx_id = TransactionId.generate(AccountId.from_string(payer)).to_string()
    # Mainnet node account 0.0.3 is used only to form a fee-estimation body.
    body = transaction_body(transaction, payer, "0.0.3", tx_id, dex.settings.deadline)
    pair = basic_types_pb2.SignaturePair(pubKeyPrefix=key)
    if key_type == "ED25519":
        pair.ed25519 = bytes(64)
    elif key_type == "ECDSA_SECP256K1":
        pair.ECDSA_secp256k1 = bytes(64)
    else:
        raise ValueError("unsupported Hedera key type")
    packet = transaction_pb2.Transaction(bodyBytes=body.SerializeToString(),
                                         sigMap=basic_types_pb2.SignatureMap(sigPair=[pair]))
    return mirror.estimate_hapi(packet.SerializeToString(), now=dex.wall_clock())
