from accounts.models import Profile


def navigation(request):
    if not request.user.is_authenticated:
        return {}
    profile = Profile.objects.filter(user=request.user).only("avatar").first()
    return {
        "navigation_profile": profile,
        "can_view_plan_statistics": request.user.has_perm("applications.view_plan_statistics"),
    }
