# Flow insesnitive points to info extractor for SVF
# A utility to parse SVF output and print source variables' points-to information on the terminal
# Based on Chaitanya's exporter.py
# Started on 29-12-25
import argparse
import re
from collections import defaultdict
from pathlib import Path
import subprocess
import shutil

def parse_pta_input(file_path):
    token_map = {}
    global_ids = set()  # node ids of global variables (SVF marks them with "Glob")
    graph = defaultdict(set)

    with open(file_path, 'r') as file:
        content = file.read()

    matches = re.findall(r"##<(?P<name>.+)> Source Loc: { (.*)?\"ln\": (?P<line>\d+),.* \"(file|fl)\": \"(?P<file>.+)\" }\nPtr (\d+)", content)
    
    for match in matches:
        name, prefix, line, _, fl, node_id = match
        token_map[int(node_id)] = (name, fl, line)
        # For globals SVF prints: { Glob "ln": 6, "fl": "test.c" }
        if prefix.strip().startswith("Glob"):
            global_ids.add(int(node_id))

    # Loc-less globals (e.g. internal statics like func.si or C++ _ZZ...) omit "ln"/"fl" in SVF output
    static_matches = re.findall(
        r"##<(?P<name>(?:_ZZ[^>]+|[^.\s>][^>]*\.[^>]+))> Source Loc: \{\s*Glob\s*\}\nPtr (\d+)",
        content,
    )
    for name, node_id in static_matches:
        token_map.setdefault(int(node_id), (name, None, None))

    matches = re.findall(r"Ptr (\d+)\s+PointsTo: {(.*)}", content) # {empty} sets don't get captured as no space after opening brace

    for match in matches:
        pointer_id, pointees = match
        graph[int(pointer_id)] = {int(pointee) for pointee in pointees.strip().split() if pointees.strip().split()[0] != "empty"}

    return graph, token_map, global_ids

def demangle(name):
    # Check if c++filt is available
    if shutil.which("c++filt"):
        try:
            # Run c++filt and get the output
            result = subprocess.run(["c++filt", "-n", name], capture_output=True, text=True, check=True)
            demangled = result.stdout.strip()
            # the result after demangling will be like f(int,int). We want just the name of the function.
            return demangled.split("(")[0] # Taking just the name part before args
        except subprocess.CalledProcessError:
            return name
    else:
        print("c++filt not found. Function names may be mangled.")
    return name

def parse_callgraph_dot(dot_file_path):
    func_map = {}
    call_graph = defaultdict(set)

    # Regex for CallGraphNode in callgraph_final.dot
    node_re = re.compile(r'Node(?P<id>0x[0-9a-f]+)\s+\[.*?label="\{CallGraphNode ID: (?P<node_id>\d+) \\{fun: (?P<func_name>.*?)\\}.*?"\];')
    
    if not Path(dot_file_path).exists():
        return call_graph, {}

    with open(dot_file_path, 'r') as f:
        for line in f:
            node_match = node_re.search(line)
            if node_match:
                func_name = node_match.group("func_name")
                demangled_name = demangle(func_name)
                # Map mangled name to demangled name
                func_map[func_name] = demangled_name

    return call_graph, func_map


def remove_dead_nodes(graph, token_map, func_name_map):
    # Pass 1: Bridge hidden nodes (nodes not in token_map)
    # If A -> B -> C and B is hidden (not in token_map), make A -> C.
    # What's not in token map? Unnamed ptrs.
    
    # We need a fixpoint loop because we might have chains of hidden nodes
    change = True
    while change:
        change = False
        hidden_nodes = [n for n in graph.keys() if n not in token_map]
        hidden_set = set(hidden_nodes) # fast look up
        
        # Build reverse graph for efficient parent lookup
        # We only care about edges pointing TO hidden nodes
        parents = defaultdict(set)
        for src, dests in graph.items():
            for dst in dests:
                if dst in hidden_set:
                    parents[dst].add(src)

        for hidden in hidden_nodes:
            # If hidden node has parents, propagate its children to them
            if hidden in parents:
                children = graph[hidden]
                for p in parents[hidden]:
                    if hidden in graph[p]: # Check existence to be safe
                        graph[p].remove(hidden)
                        graph[p].update(children)
                        change = True
            
            # Remove hidden node from graph definition
            if hidden in graph: 
                graph.pop(hidden)
                # Removing a hidden node is a change
                change = True

    # Pass 2: Clean up leaf nodes (source nodes that point to nothing)
    # and "same token" reduction.
    change = True
    while change:
        change = False
        keys = list(graph.keys()) # Copy keys
        for node in keys:
            # Case 1: Empty pointers (Leaf nodes)
            # if len(graph[node]) == 0:
            #     graph.pop(node)
            #     change = True
            #     continue
            
            # Case 2: Node points only to itself/same-token (Redundant)
            # Logic: if A -> {B} and Token(A) == Token(B), remove A.
            if len(graph[node]) == 1:
                other = list(graph[node])[0]
                if other in token_map and node in token_map and token_map[node] == token_map[other]:
                    graph.pop(node)
                    change = True
                    continue
            
            # Case 3: Prune edges to non-existent nodes (should be handled by bridging, but for safety)
            # Actually, bridging restricted itself to `graph.keys()`. 
            # If there are pointees that are NOT in graph.keys() AND NOT in token_map, they are dead ends.
            current_pointees = list(graph[node])
            for p in current_pointees:
                if p not in token_map and p not in graph:
                    graph[node].remove(p)
                    change = True

    # Pass 3: Remove functions from graph
    for node_id in list(graph.keys()):
        if token_map[node_id][0] in func_name_map.values():
            graph.pop(node_id)


# # not really required for now
# def remap_nodes(graph, token_map):
#     node_mapping = {node: idx + 3 for idx, node in enumerate(sorted(token_map.keys()))}
    
#     new_token_map = {idx: token_map[node] for node, idx in node_mapping.items()}

    
#     new_graph = defaultdict(set)
#     for ptr, points in graph.items():
#         if ptr not in node_mapping:
#             continue
#         mapped_ptr = node_mapping[ptr]
#         mapped_points = {node_mapping[p] for p in points if p in node_mapping}
#         new_graph[mapped_ptr] = mapped_points

#     return new_graph, new_token_map

def resolve_internal_static(name, func_name_map):
    """Extract (var_name, func_name) from '<func>.<var>' or C++ '_ZZ<func>E<var>', or None."""
    # C++ Itanium ABI internal static: _ZZ<mangled_func>E<var>
    # TODO(Joshi-Atharva): Explore the use of existing demangle() function here to avoid duplication of logic.
    if name.startswith("_Z"):
        if shutil.which("c++filt"):
            try:
                result = subprocess.run(["c++filt", "-n", name], capture_output=True, text=True, check=True)
                demangled = result.stdout.strip()
                if "::" in demangled:
                    func_part, var_part = demangled.rsplit("::", 1)
                    return var_part, func_part.split("(")[0]
            except subprocess.CalledProcessError:
                return None
        return None

    if "." not in name or name.startswith((".", "__const.", "llvm.")):
        return None

    if not func_name_map:
        func_part, var_part = name.split(".", 1)
        return var_part, func_part

    # Match longest prefix before '.' so dotted clones (e.g. 'foo.18.si') resolve 'foo.18' first.
    parts = name.split(".")
    for i in range(len(parts) - 1, 0, -1):
        func_part = ".".join(parts[:i])
        if func_part in func_name_map:
            return ".".join(parts[i:]), func_name_map[func_part]

    return None

def map_variables_to_functions(token_map, func_name_map, global_ids=frozenset()):
    # How the function works:
    # - I found that all functions also have dummy points-to entries in the SVF output.
    # - Along with these dummy entries, the line numbers on which they are defined are specified.
    # - So the line numbers at which a function starts are extracted from the points to output
    # - then I check between which 2 functions a variable has been defined, and assign it as belonging to the upper function.

    # Identify function start lines
    func_starts = []
    seen_funcs = set()
    
    sorted_tokens = sorted(token_map.items(), key=lambda x: int(x[1][2]) if x[1][2] is not None else -1) # Sort by line

    for _, (name, file, line) in sorted_tokens:
        # Check if the token name is one of the known function names (mangled)
        if line is not None and name in func_name_map:
            line_int = int(line)
            # Use demangled name for later suffixing? No, we store the demangled name in the entry
            demangled_name = func_name_map[name]
            entry = (file, line_int, demangled_name)
            if entry not in seen_funcs:
                func_starts.append(entry)
                seen_funcs.add(entry)
    
    func_starts.sort() # Sort by file, then line
    
    funcs_by_file = defaultdict(list)
    for f, l, n in func_starts:
        funcs_by_file[f].append((l, n))

    new_token_map = {}
    
    for node_id, (name, file, line) in token_map.items():
        if name in func_name_map:
             demangled = func_name_map[name]
             new_token_map[node_id] = (demangled, file, line)
             continue

        # Global variable: keep its plain name, no function suffix
        if node_id in global_ids:
            new_token_map[node_id] = (name, file, line)
            continue

        # Loc-less entries (e.g. internal statics); drop unrecognized compiler artifacts
        if line is None:
            resolved = resolve_internal_static(name, func_name_map)
            if resolved:
                var_name, func_name = resolved
                new_token_map[node_id] = (f"{var_name}_{func_name}", file, line)
            continue

        line_int = int(line)
             
        target_func = None
        if file in funcs_by_file:
            candidates = funcs_by_file[file]
            # TODO(Joshi-Atharva): Explore use of binary search here.
            for f_start, f_name in candidates:
                if f_start <= line_int:
                    target_func = f_name
                else:
                    break 
        
        if target_func:
            new_name = f"{name}_{target_func}"
            new_token_map[node_id] = (new_name, file, line)
        else:
            new_token_map[node_id] = (name, file, line)    
            
    return new_token_map

def build_index_to_id_map(token_map, func_name_map):
    # creates index to id map and demangles function names in pointees
    for idx in token_map.keys():
        if idx in func_name_map:
            token_map[idx] = (func_name_map[idx], token_map[idx][1], token_map[idx][2])
    return {idx: token_map[idx][0] for idx in token_map.keys()}

def display_pts_to_info(graph, id_map):
    print(f"{'Pointer':<60} {'Pointees'}")
    for pointer, pointees in graph.items():
        if pointer not in id_map:
            continue
        
        pointee_names = [id_map[p] for p in pointees if p in id_map]
        print(f"{id_map[pointer]:<60} {{{', '.join(pointee_names)}}}")


def remove_stl_pointers(graph, token_map):
    for pointer in list(graph.keys()):
        if pointer not in token_map:
            graph.pop(pointer)
            continue
        if "std::" in token_map[pointer][0]:
            graph.pop(pointer)
            continue
        for pointee in list(graph[pointer]):
            if "std::" in token_map[pointee][0]:
                graph[pointer].remove(pointee)

if __name__ == "__main__":

    parser = argparse.ArgumentParser(description="A utility to parse SVF output and print source variables' points-to information on the terminal.")
    parser.add_argument("filename", help="Input file name")
    args = parser.parse_args()
    filename = args.filename

    pta_file = filename + ".pta"
    if not Path(pta_file).exists():
        print(f"Error: {pta_file} not found")
        exit(1)

    pta_graph, token_map, global_ids = parse_pta_input(pta_file)
    
    # Parse callgraph to get function names
    dot_file = "callgraph_final.dot"
    call_graph, func_name_map = parse_callgraph_dot(dot_file) # func_name_map just maps mangled function names to demangled names. The purpose of this function is just to identify the functions present in the program
    
    # Map variables
    token_map = map_variables_to_functions(token_map, func_name_map, global_ids)

    remove_dead_nodes(pta_graph, token_map, func_name_map)

    # remove_stl_pointers(pta_graph, token_map) # seems a bit scammy, check this out carefully

    # pta_graph, token_map = remap_nodes(pta_graph, token_map)

    index_to_id_map = build_index_to_id_map(token_map, func_name_map)

    display_pts_to_info(pta_graph, index_to_id_map)