-module(dreaming).
-export([main/0]).

main() ->
    ok = io:setopts(standard_io, [binary]),
    {N, Input1} = integer(read_input([])),
    {M, Input2} = integer(Input1),
    {L, Input3} = integer(Input2),
    Graph = read_edges(M, Input3, #{}),
    {Diameter, Radii} = components(0, N, Graph, #{}, 0, []),
    Answer = join(Diameter, lists:reverse(lists:sort(Radii)), L),
    io:format("~B~n", [Answer]).

read_input(Chunks) ->
    case io:get_chars(standard_io, "", 65536) of
        eof -> iolist_to_binary(lists:reverse(Chunks));
        Chunk -> read_input([Chunk | Chunks])
    end.

integer(<<C, Rest/binary>>) when C =< 32 -> integer(Rest);
integer(Input) -> digits(Input, 0).

digits(<<C, Rest/binary>>, Value) when C >= $0, C =< $9 ->
    digits(Rest, Value * 10 + C - $0);
digits(Rest, Value) -> {Value, Rest}.

read_edges(0, _, Graph) -> Graph;
read_edges(Count, Input, Graph) ->
    {U, Input1} = integer(Input),
    {V, Input2} = integer(Input1),
    {Weight, Rest} = integer(Input2),
    NeighborsU = [{V, Weight} | maps:get(U, Graph, [])],
    NeighborsV = [{U, Weight} | maps:get(V, Graph, [])],
    read_edges(Count - 1, Rest, Graph#{U => NeighborsU, V => NeighborsV}).

components(N, N, _, _, Largest, Radii) -> {Largest, Radii};
components(V, N, Graph, Parents, Largest, Radii) when is_map_key(V, Parents) ->
    components(V + 1, N, Graph, Parents, Largest, Radii);
components(V, N, Graph, Parents, Largest, Radii) ->
    {A, _, none} = sweep(V, Graph, none),
    {B, Diameter, Marked} = sweep(A, Graph, Parents),
    Radius = path_radius(B, Diameter, Marked, Diameter),
    components(V + 1, N, Graph, Marked, max(Largest, Diameter), [Radius | Radii]).

%% A tree needs only the incoming edge to avoid revisiting vertices.
%% The second sweep retains the path back to A and marks the entire component.
sweep(Start, Graph, Parents) ->
    walk([{Start, -1, 0}], Graph, Parents, Start, 0).

walk([], _, Parents, Farthest, Longest) -> {Farthest, Longest, Parents};
walk([{V, Parent, Distance} | Rest], Graph, Parents, Farthest, Longest) ->
    Marked = case Parents of
        none -> none;
        _ -> Parents#{V => {Parent, Distance}}
    end,
    Stack = lists:foldl(fun
        ({Next, _}, Acc) when Next =:= Parent -> Acc;
        ({Next, Weight}, Acc) -> [{Next, V, Distance + Weight} | Acc]
    end, Rest, maps:get(V, Graph, [])),
    case Distance > Longest of
        true -> walk(Stack, Graph, Marked, V, Distance);
        false -> walk(Stack, Graph, Marked, Farthest, Longest)
    end.

%% A vertex on the diameter has eccentricity equal to its farther endpoint.
path_radius(-1, _, _, Best) -> Best;
path_radius(V, Diameter, Parents, Best) ->
    {Parent, FromA} = maps:get(V, Parents),
    path_radius(Parent, Diameter, Parents, min(Best, max(FromA, Diameter - FromA))).

%% Connect all centers to the center with the largest radius.
join(Diameter, [A, B, C | _], L) -> lists:max([Diameter, A + B + L, B + C + 2 * L]);
join(Diameter, [A, B], L) -> max(Diameter, A + B + L);
join(Diameter, _, _) -> Diameter.
