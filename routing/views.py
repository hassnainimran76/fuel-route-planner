import json

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from rest_framework.response import Response
from rest_framework.views import APIView

from .services.geocoding import GeocodeError
from .services.optimizer import NoFeasiblePlan
from .services.planner import STRATEGIES, build_plan, get_cached_plan
from .services.routing_api import RoutingError


def _params(request):
    src = request.data if request.method == "POST" else request.query_params
    start = (src.get("start") or "").strip()
    finish = (src.get("finish") or "").strip()
    start_tank = (src.get("start_tank") or "full").strip().lower()
    corridor = src.get("corridor_miles")
    strategy = (src.get("strategy") or "practical").strip().lower()
    return start, finish, start_tank, corridor, strategy


class RoutePlanView(APIView):
    """
    GET  /api/route/?start=Chicago, IL&finish=Denver, CO
    POST /api/route/  {"start": "Chicago, IL", "finish": "Denver, CO"}

    Optional: start_tank=full|empty (default full), corridor_miles (1-25, default 10),
              strategy=practical|cheapest (default practical).
    """

    def get(self, request):
        return self._handle(request)

    def post(self, request):
        return self._handle(request)

    def _handle(self, request):
        start, finish, start_tank, corridor, strategy = _params(request)
        if not start or not finish:
            return Response({"error": "Both 'start' and 'finish' are required."}, status=400)
        if strategy not in STRATEGIES:
            return Response({"error": "strategy must be 'practical' or 'cheapest'."}, status=400)
        if start_tank not in ("full", "empty"):
            return Response({"error": "start_tank must be 'full' or 'empty'."}, status=400)
        if corridor is not None:
            try:
                corridor = float(corridor)
            except (TypeError, ValueError):
                return Response({"error": "corridor_miles must be a number."}, status=400)
            if not 1 <= corridor <= 25:
                return Response({"error": "corridor_miles must be between 1 and 25."}, status=400)

        try:
            result = build_plan(start, finish, start_tank=start_tank, corridor_miles=corridor,
                                strategy=strategy)
        except GeocodeError as exc:
            return Response({"error": str(exc)}, status=400)
        except NoFeasiblePlan as exc:
            return Response({"error": str(exc)}, status=422)
        except RoutingError as exc:
            return Response({"error": str(exc)}, status=502)

        body = dict(result)
        body["map_url"] = request.build_absolute_uri(reverse("route-map", args=[result["map_key"]]))
        return Response(body)


def route_map(request, map_key):
    """HTML map for a plan computed by the API (served from cache, no new routing call)."""
    plan = get_cached_plan(map_key)
    if not plan:
        raise Http404("Map expired. Call /api/route/ again.")
    return render(request, "routing/map.html", {"plan": plan, "plan_json": json.dumps(plan)})


def home(request):
    return render(request, "routing/home.html")
