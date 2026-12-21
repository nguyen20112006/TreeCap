// TreeCap research artifact
// Reserved-layer routing benchmarks
// Exact Steiner recurrence on the uncontracted grid, with zero-cost wires.
#include <algorithm>
#include <queue>
#include <vector>
#include <utility>
using namespace std;
extern "C" __declspec(dllexport) int price(int w,int h,int nt,const int* pins,
        const unsigned char* blocked,int cap,unsigned char* footprint){
    const int size=2*w*h, masks=1<<nt, inf=cap+1;
    vector<vector<int>> adj(size);
    for(int u=0;u<size;u++) if(!blocked[u]){
        int pos=u%2?u/(2*w):u/2%w, limit=u%2?h:w, stride=u%2?2*w:2;
        for(int v:{u^1,pos?u-stride:-1,pos+1<limit?u+stride:-1})
            if(v>=0 && !blocked[v])adj[u].push_back(v);
    }
    vector<int> d(masks*size,inf),parent(masks*size,0);
    for(int j=0;j<nt;j++){
        if(blocked[pins[j]])return inf;
        d[(1<<j)*size+pins[j]]=0;
    }
    for(int m=1;m<masks;m++){
        int *row=&d[m*size], *par=&parent[m*size];
        for(int a=(m-1)&m;a;a=(a-1)&m){
            int b=a^m;
            if(a>b)continue;
            for(int u=0;u<size;u++){
                int t=d[a*size+u]+d[b*size+u];
                if(t<row[u]){row[u]=t;par[u]=-a;}
            }
        }
        vector<vector<int>> bucket(cap+1);
        for(int u=0;u<size;u++)if(row[u]<=cap)bucket[row[u]].push_back(u);
        for(int t=0;t<=cap;t++){
            auto &q=bucket[t];
            for(size_t i=0;i<q.size();i++){
                int u=q[i];
                if(row[u]!=t)continue;
                for(int v:adj[u]){
                    int z=t+((u^1)==v);
                    if(z<row[v]){row[v]=z;par[v]=u+1;bucket[z].push_back(v);}
                }
            }
        }
    }
    int full=masks-1,root=pins[0],val=d[full*size+root];
    if(val>cap || !footprint)return val;
    vector<pair<int,int>> todo{{full,root}};
    while(!todo.empty()){
        auto [m,u]=todo.back();todo.pop_back();footprint[u]=1;
        int pred=parent[m*size+u];
        if(pred>0)todo.push_back({m,pred-1});
        if(pred<0){todo.push_back({-pred,u});todo.push_back({m^(-pred),u});}
    }
    return val;
}
