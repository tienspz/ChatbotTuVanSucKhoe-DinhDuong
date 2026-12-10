from fastapi import Request

from app.services.chat import ChatApplicationService


def get_chat_service(request: Request) -> ChatApplicationService:
    return request.app.state.chat_service
