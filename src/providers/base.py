"""
Interfaz base para proveedores de LLM.
Todo provider debe implementar esta clase.
"""

from abc import ABC, abstractmethod


class BaseLLMProvider(ABC):

    @abstractmethod
    def extract(self, system_prompt: str, user_prompt: str) -> dict:
        """
        Llama al modelo con los prompts dados y retorna un dict con los datos extraidos.

        Args:
            system_prompt: Instrucciones del sistema para el modelo.
            user_prompt:   Texto del negocio + instruccion de extraccion.

        Returns:
            dict con los campos extraidos. Los campos no encontrados deben ser None.

        Raises:
            ValueError: Si la respuesta del modelo no es JSON valido.
        """

    @abstractmethod
    def get_last_cost_usd(self) -> float:
        """Retorna el costo en USD de la ultima llamada realizada."""
