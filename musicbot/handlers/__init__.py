from aiogram import Router

from . import admin, inline, menu, recognize, search, settings, social, tracks

router = Router()
# search goes last: it catches any plain text as a query.
router.include_routers(
    admin.router, social.router, menu.router, settings.router, tracks.router, inline.router, recognize.router,
    search.router,
)
