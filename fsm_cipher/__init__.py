"""Block cipher based on an ensemble of finite state machines (A_sigma, A_mu, A_rho)."""
from .cipher import FSMCipher

__all__ = ["FSMCipher"]
